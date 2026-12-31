"""Risk rules.

Rules are written from the point of view of the party *receiving* the contract: usually a
freelancer, consultant or small business signing someone else's paper. Each rule looks at
one clause at a time; contract-level rules (missing protections) live in ``contract_rules``.

A rule is a small, testable unit: triggers (regexes that must match), mitigators (regexes
that cancel the finding when present in the same clause) and a severity, which can be a
function of the clause text (for example a 90-day payment window is worse than 50 days).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from .extractors import duration_in_months, parse_number, payment_days
from .models import Clause, Finding, KeyTerm, Severity

SeverityFn = Callable[[str, re.Match], Severity | None]

CATEGORIES = {
    "financial": "Payment & Financial",
    "liability": "Liability & Indemnity",
    "ip": "Intellectual Property",
    "restrictive": "Non-Compete & Restrictions",
    "termination": "Termination & Term",
    "control": "One-Sided Control",
    "legal": "Governing Law & Disputes",
    "confidentiality": "Confidentiality & Data",
    "completeness": "Missing Protections",
}

_SENTENCE_SPLIT = re.compile(r"(?<=[.;!?])\s+(?=[A-Z\"(])")


def evidence_sentence(text: str, match: re.Match) -> str:
    """Return the sentence in ``text`` that contains ``match``."""
    start = 0
    for sentence in _SENTENCE_SPLIT.split(text):
        idx = text.find(sentence, start)
        if idx <= match.start() < idx + len(sentence) + 1:
            return sentence.strip()
        start = idx + len(sentence)
    return text[max(0, match.start() - 80): match.end() + 80].strip()


def _is_contents_list(sentence: str) -> bool:
    """A table of contents ('10.6 Waiver of Jury ..... 34') names clauses without agreeing to them."""
    return bool(re.search(r"\.{5,}", sentence)) or len(re.findall(r"\b\d{1,2}\.\d{1,2}\b", sentence)) >= 5


@dataclass
class Rule:
    id: str
    title: str
    category: str
    severity: Severity | SeverityFn
    triggers: tuple[str, ...]
    explanation: str
    recommendation: str
    suggested_redline: str | None = None
    mitigators: tuple[str, ...] = ()
    # Checked on the sentence that matched, not the whole clause: every ``needs`` pattern must be
    # there and no ``unless`` pattern may be. Real contracts pack many topics into one clause.
    needs: tuple[str, ...] = ()
    unless: tuple[str, ...] = ()
    clause_types: tuple[str, ...] | None = None
    _compiled: list[re.Pattern] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        flags = re.IGNORECASE | re.DOTALL
        def compile_all(patterns: tuple[str, ...]) -> list[re.Pattern]:
            # PDF lines break anywhere, so a space in a pattern also matches a line break.
            return [re.compile(p.replace(" ", r"\s"), flags) for p in patterns]

        self._compiled = compile_all(self.triggers)
        self._mitigators = compile_all(self.mitigators)
        self._needs = compile_all(self.needs)
        self._unless = compile_all(self.unless)

    def evaluate(self, clause: Clause) -> Finding | None:
        if self.clause_types and clause.clause_type not in self.clause_types:
            return None
        text = clause.text
        if any(m.search(text) for m in self._mitigators):
            return None
        for pattern in self._compiled:
            for match in pattern.finditer(text):
                sentence = evidence_sentence(text, match)
                if _is_contents_list(sentence):
                    continue
                if not all(r.search(sentence) for r in self._needs):
                    continue
                if any(r.search(sentence) for r in self._unless):
                    continue
                severity = self.severity(text, match) if callable(self.severity) else self.severity
                if severity is None:
                    continue
                return Finding(
                    rule_id=self.id,
                    title=self.title,
                    category=self.category,
                    severity=severity,
                    explanation=self.explanation,
                    recommendation=self.recommendation,
                    suggested_redline=self.suggested_redline,
                    clause_index=clause.index,
                    clause_label=clause.label,
                    evidence=sentence,
                )
        return None


# --- severity helpers -----------------------------------------------------------------

def _payment_window(text: str, _match: re.Match) -> Severity | None:
    days = payment_days(evidence_sentence(text, _match))
    if days is None or days <= 45:
        return None
    return Severity.HIGH if days > 60 else Severity.MEDIUM


def _restriction_length(base_short: Severity, base_mid: Severity, base_long: Severity):
    def severity(text: str, match: re.Match) -> Severity:
        months = duration_in_months(text[match.start():])
        if months is None:
            months = duration_in_months(text)
        if months is None:
            return base_mid
        if months <= 6:
            return base_short
        if months <= 12:
            return base_mid
        return base_long

    return severity


def _renewal_notice(text: str, _match: re.Match) -> Severity:
    notice = re.search(r"at least\s+(.{1,25}?)\s+days|(\S+(?:\s*\(\d+\))?)\s+days'? (?:written )?notice",
                       text, re.IGNORECASE)
    if notice:
        days = parse_number(notice.group(1) or notice.group(2))
        if days and days >= 60:
            return Severity.MEDIUM
    return Severity.LOW


_INDEMNITOR = re.compile(r"(\w+)\s+(?:shall|will|agrees? to)\s+(?:\w+,? (?:and )?){0,4}indemnify", re.IGNORECASE)


_OWN_FAULT = re.compile(r"negligen|misconduct|\bbreach|infring|misappropriat|untrue|misrepresent|"
                        r"false statement|violation|"
                        r"failure (?:to|of|by)", re.IGNORECASE)
_ANY_FAULT = re.compile(r"any (?:alleged )?(?:act|action)s?,? or (?:omission|failure)|"
                        r"regardless of (?:how|the|cause)|however caused|"
                        r"in connection with (?:the )?performance|exercise by|any claim (?:related|relating) to|"
                        r"whether or not caused", re.IGNORECASE)


def _indemnity_severity(text: str, match: re.Match) -> Severity | None:
    # Two different parties indemnifying each other in the same clause is a mutual indemnity.
    if len({m.group(1).lower() for m in _INDEMNITOR.finditer(text)}) >= 2:
        return None
    # Tied to that party's own fault it is the normal, fair kind, unless a wider ground is added.
    sentence = evidence_sentence(text, match)
    if _OWN_FAULT.search(sentence) and not _ANY_FAULT.search(sentence):
        return None
    return Severity.CRITICAL if re.search(r"regardless of (?:the )?cause", text, re.I) else Severity.HIGH


_NOTICE_PAIR = re.compile(
    r"(?P<party>[A-Z][a-z]+) may terminate[^.]*?(?:on|upon|with|by giving)\s+"
    r"(?P<n>[\w]+(?:\s*\(\d+\))?)\s+days",
)


def _notice_asymmetry(text: str, _match: re.Match) -> Severity | None:
    periods: dict[str, int] = {}
    for m in _NOTICE_PAIR.finditer(text):
        if m.group("party") == "Party":  # "Either Party may terminate" is mutual
            continue
        n = parse_number(m.group("n"))
        if n:
            periods[m.group("party")] = n
    if len(periods) >= 2 and max(periods.values()) >= 2 * min(periods.values()):
        return Severity.MEDIUM
    return None


# --- clause-level rules ---------------------------------------------------------------

RULES: tuple[Rule, ...] = (
    # Financial
    Rule(
        "PAY_LONG_WINDOW", "Long payment window", "financial", _payment_window,
        (r"\b(?:within|net|payable)\b",),
        "Payment is due more than 45 days after invoicing or acceptance, which strains cash "
        "flow and increases the chance of non-payment.",
        "Negotiate Net 15 or Net 30, ideally with an upfront deposit and milestone payments.",
        "Invoices are payable within fifteen (15) days of receipt.",
        clause_types=("payment",),
        needs=(r"\bpa(?:y|yable|yment|id)\b|invoice|\bnet\b",),
        unless=(r"\bcur(?:e|ed|ing)\b|default|statement|\baudit|shortfall|deficien|repair|\bship|buy-?out|"
                r"right to (?:make|purchase)|to purchase|severance|employment|dividend|franchise agreement|"
                r"prior to the expir",),
    ),
    Rule(
        "PAY_SUBJECTIVE_ACCEPTANCE", "Payment depends on subjective approval", "financial",
        Severity.HIGH,
        (r"\b(?:accept(?:ance|ed)?|approv\w+|satisf\w+)[^.;]{0,90}sole discretion",
         r"sole discretion[^.;]{0,60}\baccept",
         r"withhold payment", r"unreasonably deems", r"pay[- ]when[- ]paid"),
        "The other side can delay or refuse payment by simply not 'accepting' the work. There "
        "is no objective acceptance test or deemed-acceptance period.",
        "Add objective acceptance criteria and deemed acceptance if no written rejection with "
        "reasons is received within a short window (e.g. 5 business days).",
        "Deliverables are deemed accepted unless Client gives written notice of a material "
        "non-conformity with the Statement of Work within five (5) business days of delivery.",
        needs=(r"expense|deliverable|milestone|invoice|payment|\bpay\b|\bwork\b",),
        unless=(r"disput|claim, demand|neither party may|either party may|franchis|payments? in a manner|"
                r"trademark|\blogos?\b|advertis|assign(?:ment|s)?\b|sublicens|confidential|disclos",),
    ),
    Rule(
        "UNLIMITED_REVISIONS", "Unlimited revisions / unpaid scope changes", "financial",
        Severity.MEDIUM,
        (r"unlimited revisions", r"until (?:the )?\w+ is (?:fully |completely )?satisfied",
         r"change the scope[^.]*without additional (?:charge|cost|fee)",
         r"without additional (?:charge|cost|fee)"),
        "Open-ended revisions or free scope changes let the project grow without extra pay.",
        "Cap revisions (e.g. two rounds per deliverable) and require paid, written change "
        "orders for anything outside the agreed scope.",
        "The fee includes up to two (2) rounds of revisions. Additional revisions or scope "
        "changes will be billed at the agreed hourly rate under a written change order.",
        mitigators=(r"change order", r"quoted separately", r"billed (?:separately|at)"),
        needs=(r"revis|chang|scope|satisfied|modif|additional work|rework",),
    ),
    Rule(
        "PENALTY_DELAY", "Delay penalties / liquidated damages", "financial",
        lambda text, m: Severity.HIGH if re.search(r"each day|per day|daily", text, re.I)
        else Severity.MEDIUM,
        (r"liquidated damages", r"penalt(?:y|ies) of\b", r"(?:pay|deduct|charge|levy|impose)\w*[^.;]{0,60}penalt",
         r"penalt(?:y|ies)[^.;]{0,60}(?:each|per) (?:day|week)"),
        "Penalties for delay can wipe out the fee, especially when charged per day without a "
        "cap and regardless of who caused the delay.",
        "Remove the penalty or cap it (e.g. 10% of the milestone fee), and exclude delays "
        "caused by the client, such as late feedback or content.",
        "Any delay credits shall not exceed ten percent (10%) of the fee for the affected "
        "milestone and shall not apply to delays caused by Client.",
        mitigators=(r"(?:shall not|not to) exceed", r"capped at"),
        needs=(r"delay|\blate\b|fail|overdue|miss(?:es|ed)?\b|not (?:completed?|delivered)|deadline|breach|"
               r"each day|per day|per week|daily|terminat",),
        unless=(r"without (?:the )?(?:payment of )?(?:any )?(?:\w+ )?penalt", r"no penalt",
                r"penalt(?:y|ies) of (?:perjury|law)",
                r"indemnif|\btax(?:es)?\b|insurance|requir(?:ing|es?) |prohibit|remed"),
    ),
    Rule(
        "PRICE_INCREASE", "Unilateral price increases", "financial", Severity.MEDIUM,
        (r"(?:increase|change|revise) (?:the |its |any )?(?:fees|prices|charges) at any time",),
        "The provider can raise prices mid-term with only notice.",
        "Fix prices for the current term and limit renewal increases (e.g. max 5% or CPI).",
        "Fees are fixed for the then-current term; any increase on renewal shall not exceed "
        "five percent (5%) and requires sixty (60) days' prior written notice.",
    ),

    # Liability & indemnity
    Rule(
        "LIABILITY_UNLIMITED", "Unlimited liability", "liability", Severity.CRITICAL,
        (r"liability[^.]*(?:shall be|is) unlimited", r"unlimited liability",
         r"(?:shall be|is) liable for all[^.]*(?:consequential|indirect)",
         r"liable for any and all[^.]*damages"),
        "You could be personally responsible for losses far larger than the contract value, "
        "including the other side's lost profits.",
        "Cap total liability at the fees paid under the contract and exclude indirect and "
        "consequential damages for both parties.",
        "Neither party shall be liable for indirect, incidental or consequential damages. "
        "Each party's aggregate liability shall not exceed the total fees paid under this "
        "Agreement.",
        mitigators=(r"neither party shall be liable", r"aggregate liability[^.]*not exceed"),
        unless=(r"unlimited liability compan",),
    ),
    Rule(
        "LIABILITY_ONE_SIDED", "One-sided liability exclusion", "liability", Severity.HIGH,
        (r"(?<!neither )(?:client|company|customer|provider) shall not be liable[^.]*"
         r"(?:any damages whatsoever|for any reason)",),
        "Only one party's liability is excluded, so the risk allocation is one-way.",
        "Make limitation and exclusion of liability mutual.",
        "The limitations in this Section apply equally to both parties.",
        mitigators=(r"neither party", r"each party", r"mutual"),
    ),
    Rule(
        "LIABILITY_LOW_CAP", "Very low liability cap for the other side", "liability",
        Severity.MEDIUM,
        (r"(?:liability|liable)[^.]*(?:not )?exceed[^.]*\b(?:one|1|two|2|three|3)\s*(?:\(\d\)\s*)?"
         r"months?",
         r"(?:liability|liable)[^.]*limited to[^.]*\b(?:one|1|two|2|three|3)\s*(?:\(\d\)\s*)?months?"),
        "The other side's liability is capped at a tiny amount (a month or so of fees), which "
        "may not cover a real data or service failure.",
        "Ask for a cap of at least 12 months of fees, with carve-outs for data breaches, "
        "confidentiality and indemnity obligations.",
        "Provider's aggregate liability shall not exceed the fees paid in the twelve (12) "
        "months preceding the claim, except for breaches of confidentiality or data protection.",
    ),
    Rule(
        "DATA_LOSS_EXCLUSION", "No liability for data loss", "liability", Severity.MEDIUM,
        (r"not be liable for (?:any )?loss of (?:or damage to )?data",),
        "The provider disclaims responsibility for losing your data, which is often the main "
        "risk in a software service.",
        "Require backups, a recovery-time commitment, and liability for data loss caused by "
        "the provider's breach.",
        "Provider shall maintain daily backups of Customer Data and is liable for loss of "
        "Customer Data caused by its breach of this Agreement.",
    ),
    Rule(
        "INDEMNITY_BROAD", "Broad one-way indemnity", "liability", _indemnity_severity,
        (r"\bindemnify\b[^.]*any and all", r"\bindemnify\b[^.]*regardless of"),
        "You must cover the other side's losses from any claim connected to the work, even "
        "ones you did not cause.",
        "Limit indemnity to third-party claims caused by your own negligence or wilful "
        "misconduct, make it mutual, and subject it to the liability cap.",
        "Each party shall indemnify the other against third-party claims to the extent caused "
        "by its own negligence or wilful misconduct, subject to the limitation of liability.",
        mitigators=(r"to the extent caused", r"each party shall indemnify", r"mutual"),
        # An indemnity that is mutual or tied to that party's own fault is the normal, fair kind.
        unless=(r"each (?:party|of the parties)|either party|the other party|obligated by",
                r"to the extent (?:caused|arising|resulting)",
                r"obligations? to indemnify|conditioned upon|limitations? of claims",
                r"(?:following|from|of|to):\s*(?:\[\*+\])?$"),
    ),

    # Intellectual property
    Rule(
        "IP_BEFORE_PAYMENT", "IP transfers before you are paid", "ip", Severity.HIGH,
        (r"(?:property of|owned by|assigns?)[^.]*(?:immediately(?! (?:prior|preceding|before|following|after))|"
         r"upon creation|as created)",
         r"(?:immediately(?! (?:prior|preceding|before|following|after))|upon creation)[^.]*(?:property|owner)"),
        "Ownership moves to the client as soon as work is created, so you lose leverage if "
        "they don't pay.",
        "Transfer IP only on receipt of full payment; until then, grant a limited licence.",
        "Upon receipt of full payment, Contractor assigns to Client all rights in the final "
        "deliverables.",
        mitigators=(r"upon (?:receipt of )?(?:full |final )?payment", r"upon payment of"),
        needs=(r"intellectual|copyright|work product|deliverables?|inventions?|designs?\b|code|\bworks?\b|created|"
               r"creation",),
        unless=(r"terminat|expir|return|notif|bankrupt|insolv|cease|change of control|report",),
    ),
    Rule(
        "IP_PREEXISTING", "Assignment of pre-existing IP and tools", "ip", Severity.CRITICAL,
        (r"assign\w*[^.]*(?:pre-existing|prior inventions|whether or not related|background ip)",),
        "You would hand over your own reusable code, templates, libraries or know-how, not just "
        "the deliverables for this project.",
        "Exclude pre-existing materials and general tools; grant a non-exclusive licence to "
        "use them inside the deliverables instead.",
        "Contractor retains all rights in pre-existing materials and tools, and grants Client a "
        "non-exclusive, perpetual licence to use them as incorporated in the deliverables.",
        mitigators=(r"retains? (?:all )?(?:rights|ownership)",),
    ),
    Rule(
        "MORAL_RIGHTS_WAIVER", "Moral rights waived", "ip", Severity.LOW,
        (r"waives? (?:all )?moral rights",),
        "You give up the right to be credited and to object to changes to your work.",
        "Keep attribution rights, or at least the right to list the project in your portfolio.",
    ),
    Rule(
        "PORTFOLIO_BAN", "Cannot show the work in your portfolio", "ip", Severity.LOW,
        (r"\b(?:not|never)\b[^.;]{0,120}portfolio", r"not disclose the existence of this agreement"),
        "You can't use the project to win future work.",
        "Allow portfolio use after public launch, excluding confidential details.",
        "Contractor may display the deliverables in its portfolio after public launch.",
        mitigators=(r"may display[^.]*portfolio",),
        unless=(r"invest|securit(?:y|ies)|patent portfolio|product portfolio|merchant",),
    ),

    # Restrictive covenants
    Rule(
        "NON_COMPETE", "Non-compete restriction", "restrictive",
        _restriction_length(Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL),
        (r"(?:shall|will|may|agrees?) not (?:to )?[^.;]{0,160}(?:competitors?\b|competing business|\bcompete with\b)",),
        "You are barred from working for other businesses in the same market. Long or "
        "wide non-competes can block your main source of income. (In India, post-termination "
        "non-competes are largely unenforceable under Section 27 of the Contract Act, but "
        "they still create dispute risk.)",
        "Delete the non-compete or narrow it to named direct competitors, during the "
        "engagement only.",
        "During the term only, Contractor will not provide substantially similar services to "
        "the competitors named in Schedule B.",
        unless=(r"arbitrat|disclos|advertis|banner|sponsor|consent to|shall not apply|solicit|negotiat|"
                r"without restriction|required to",),
    ),
    Rule(
        "EXCLUSIVITY", "Exclusivity: no other clients", "restrictive", Severity.HIGH,
        (r"exclusively for", r"not accept (?:any )?other (?:engagements|clients|work|projects)",
         r"shall not work for any other"),
        "You can't take other clients while the contract runs, which makes this an employment "
        "relationship without employment benefits.",
        "Remove exclusivity or ask for a retainer that compensates for it.",
        "Contractor is an independent contractor and is free to provide services to others.",
        mitigators=(r"free to (?:work|provide)",),
        unless=(r"(?:used?|using|database|intended|solely and|reserved|maintained)\b[^.;]{0,40}exclusively for",
                r"exclusively for (?:the )?(?:our|your|its|their|benefit|purpose|promotion|advertis|storage|"
                r"convenience)"),
    ),
    Rule(
        "NON_SOLICIT", "Non-solicitation of staff or customers", "restrictive",
        _restriction_length(Severity.LOW, Severity.LOW, Severity.MEDIUM),
        (r"not (?:directly or indirectly )?(?:solicit|hire)",
         r"neither party (?:will|shall) (?:directly or indirectly )?(?:solicit|hire)"),
        "Restricts who you can work with or hire after the contract ends.",
        "Limit to 12 months and to people you actually worked with on the project.",
        "For twelve (12) months after termination, neither party shall solicit employees of "
        "the other with whom it worked directly on the project.",
        needs=(r"employ|staff|personnel|customer|client|consultant|contractor|supplier|member",),
        unless=(r"convicted|felony|debarred|solicit the return|orders for",),
    ),

    # Termination & term
    Rule(
        "TERMINATION_AT_WILL_ONE_SIDED", "Other side can terminate at will", "termination",
        Severity.HIGH,
        (r"(?:client|company|provider|customer) may (?:suspend or )?terminate[^.]*"
         r"(?:at any time|for any reason|without cause|no reason|without notice)",),
        "The other side can end the contract instantly while you have no equivalent right "
        "and no guaranteed payment for work in progress.",
        "Make termination for convenience mutual, require reasonable notice (e.g. 14 days) "
        "and payment for all work performed to the termination date.",
        "Either party may terminate for convenience on fourteen (14) days' written notice. "
        "Client shall pay for all work performed up to the termination date.",
        mitigators=(r"either party may terminate",),
        unless=(r"(?<!or )\bfor cause\b",),
    ),
    Rule(
        "NO_PAY_ON_TERMINATION", "No payment for work done if terminated", "termination",
        Severity.CRITICAL,
        (r"no (?:obligation|liability) to pay", r"not (?:be )?(?:obliged|required) to pay"),
        "If the contract is ended early, completed but un-accepted work may never be paid.",
        "Require payment for all work performed (pro rata) up to the termination date, plus "
        "any non-cancellable costs.",
        "On termination, Client shall pay for all work performed and expenses incurred up to "
        "the termination date.",
        needs=(r"terminat|cancel|incomplete|partial|not accepted|unaccepted|work (?:performed|done|in progress)",),
        unless=(r"cancellation charges|income tax|rejected product|commission",),
    ),
    Rule(
        "LOCK_IN", "You cannot exit the contract", "termination", Severity.MEDIUM,
        (r"(?:contractor|consultant|customer|designer|vendor) may not terminate",
         r"(?:contractor|consultant|customer) may terminate only"),
        "You are locked in while the other side keeps flexibility.",
        "Add a right for you to terminate on notice and for the other side's material breach "
        "(including non-payment).",
        "Either party may terminate this Agreement if the other party materially breaches it "
        "and fails to cure within fifteen (15) days of written notice.",
    ),
    Rule(
        "NOTICE_ASYMMETRY", "Unequal termination notice periods", "termination",
        _notice_asymmetry, (r"may terminate",),
        "The parties have very different notice periods, so one side can leave much faster.",
        "Use the same notice period for both parties.",
        "Either party may terminate this Agreement on thirty (30) days' written notice.",
    ),
    Rule(
        "AUTO_RENEWAL", "Automatic renewal", "termination", _renewal_notice,
        (r"automatic(?:ally)? renew", r"auto-renew"),
        "The contract renews itself unless you remember to cancel inside a notice window.",
        "Prefer renewal by mutual written agreement, or a short opt-out window (30 days) with "
        "a reminder from the other side before renewal.",
        "This Agreement renews only by mutual written agreement of the parties.",
        unless=(r"not (?:be )?automatic", r"(?:have|has) the meaning", r"\bno automatic"),
    ),

    # One-sided control
    Rule(
        "UNILATERAL_AMENDMENT", "Other side can change the terms alone", "control",
        Severity.HIGH,
        (r"may (?:modify|amend|change|update)(?: or (?:modify|amend|change|update))? "
         r"(?:the |these |this |any )?(?:terms|agreement)[^.]*(?:at any time|sole discretion|posting)",
         r"reserves the right to (?:modify|amend|change|update)[^.]*(?:terms|agreement)",
         r"continued use[^.]*constitutes acceptance"),
        "Whatever you negotiate can be rewritten later without your signature.",
        "Require amendments to be in writing and signed by both parties.",
        "This Agreement may be amended only by a written document signed by both parties.",
        mitigators=(r"signed by both", r"mutual(?:ly)? (?:written )?agree"),
        unless=(r"other parties|other franchis",),
    ),
    Rule(
        "ASSIGNMENT_ONE_SIDED", "One-sided assignment right", "control", Severity.LOW,
        (r"may assign[^.]*without[^.]{0,40}consent",),
        "The other side can transfer the contract (and your obligations) to anyone.",
        "Make assignment mutual and require consent, except on a merger or sale of business.",
        "Neither party may assign this Agreement without the other's prior written consent, "
        "not to be unreasonably withheld.",
        mitigators=(r"neither party may assign",),
        unless=(r"\b(?:either|each|any|no) (?:party|of the parties)\b[^.;]{0,40}\b(?:may|shall have the right)",
                r"\beach may assign|\beither \w+ or \w+ may assign"),
    ),

    # Governing law & disputes
    Rule(
        "JURY_CLASS_WAIVER", "Waiver of jury trial / class action", "legal", Severity.MEDIUM,
        (r"waives?[^.]*(?:jury|class action)",),
        "You give up procedural rights that can be important in a dispute with a larger party.",
        "Strike the waiver or make it mutual.",
        # State-law notices and contents pages mention the waiver without making one.
        unless=(r"requir(?:ing|es?)\b|prohibit", r"waiver of (?:trial by jury|jury trials?)\W+\d"),
    ),

    # Confidentiality & data
    Rule(
        "CONFIDENTIALITY_PERPETUAL", "Confidentiality never ends", "confidentiality",
        Severity.MEDIUM,
        (r"in perpetuity", r"perpetual(?:ly)?\b[^.]*confiden", r"confiden[^.]*perpetual",
         r"indefinitely"),
        "Obligations with no end date are hard to comply with and keep you exposed forever.",
        "Limit confidentiality to 2-5 years after termination (trade secrets can be longer), "
        "with standard exclusions for public or independently developed information.",
        "The obligations in this Section continue for three (3) years after termination.",
        mitigators=(r"trade secrets?",),
        needs=(r"confiden|non-disclosure|proprietary information|\bsecrecy\b",),
        unless=(r"licen[cs]e|sublicens|not (?:be )?(?:in perpetuity|perpetual|indefinite)",),
    ),
    Rule(
        "DATA_TRANSFER", "Unrestricted data transfer or use", "confidentiality",
        Severity.MEDIUM,
        (r"transfer[^.]*data to any country", r"may use[^.]*customer data"),
        "The provider may move or reuse your data broadly. For Indian businesses this can "
        "create compliance issues under the Digital Personal Data Protection Act, 2023.",
        "Require a data processing agreement, a list of sub-processors, and limits on "
        "cross-border transfers and secondary use.",
        "Provider shall process Customer Data only to provide the Service, under a data "
        "processing agreement, and shall not transfer it outside India without consent.",
    ),
    Rule(
        "WARRANTY_DISCLAIMER", "'As is' with no warranties", "confidentiality", Severity.LOW,
        (r"(?:\"as[- ]is[,.]?\"|\bas[- ]is\b(?= basis|,? without| and))[^.]*(?:disclaim|without)",
         r"disclaims all warranties"),
        "No promise that the service will work as described.",
        "Ask for a basic performance warranty and an uptime SLA with service credits.",
        "Provider warrants that the Service will perform materially in accordance with its "
        "documentation and will meet a 99.5% monthly uptime commitment.",
    ),
)


def evaluate_clause(clause: Clause) -> list[Finding]:
    findings = []
    for rule in RULES:
        finding = rule.evaluate(clause)
        if finding:
            findings.append(finding)
    return findings


# --- findings from the trained clause model -------------------------------------------

# Only terms where a miss is expensive become scored findings. The rules stay in charge: if any
# listed rule already fired in the contract, the model adds nothing.
_MODEL_FINDINGS: dict[str, tuple[tuple[str, ...], str, str, str]] = {
    "non_compete": (
        ("NON_COMPETE",), "Possible non-compete", "restrictive",
        "This wording restricts competing activity. It may limit who else you can work for."),
    "exclusivity": (
        ("EXCLUSIVITY",), "Possible exclusivity commitment", "restrictive",
        "This wording commits one side to deal only with the other, which can block other income "
        "or suppliers."),
}


def model_findings(terms: list[KeyTerm], findings: list[Finding]) -> list[Finding]:
    """Medium-severity findings for high-stakes terms the regex rules did not see."""
    fired = {f.rule_id for f in findings}
    extra = []
    for key, (rules, title, category, explanation) in _MODEL_FINDINGS.items():
        hits = [t for t in terms if t.key == key]
        if not hits or fired & set(rules):
            continue
        best = max(hits, key=lambda t: t.confidence)
        extra.append(Finding(
            f"MODEL_{key.upper()}", title, category, Severity.MEDIUM,
            f"{explanation} Found by the trained clause model ({best.confidence:.0%} confidence), so "
            "read the sentence yourself.",
            best.question, None, best.clause_index, best.clause_label, best.passage))
    return extra


# --- contract-level rules -------------------------------------------------------------

KIND_LABELS = {"nda": "NDA", "saas": "SaaS subscription", "services": "services"}


def detect_contract_kind(text: str) -> str:
    head = text[:400].lower()
    if "non-disclosure" in head or "confidentiality agreement" in head or re.search(r"\bnda\b", head):
        return "nda"
    if re.search(r"software-as-a-service|saas|subscription|terms of service", head):
        return "saas"
    return "services"


def _missing(rule_id: str, title: str, severity: Severity, explanation: str,
             recommendation: str, redline: str | None = None) -> Finding:
    return Finding(rule_id, title, "completeness", severity, explanation, recommendation,
                   redline, clause_index=None, clause_label="Whole contract")


def contract_rules(text: str, clauses: list[Clause], home_jurisdiction: str | None,
                   governing_law: str | None, terms: set[str] = frozenset()) -> list[Finding]:
    """Checks that need the whole contract: missing protections, foreign governing law.

    ``terms`` are the keys the trained clause model located; a protection it found isn't missing.
    """
    lower = text.lower()
    kind = detect_contract_kind(text)
    types = {c.clause_type for c in clauses}
    findings: list[Finding] = []

    if kind != "nda":
        has_cap = re.search(r"(?:shall not|not to) exceed|limited to|liability cap", lower)
        if "liability" not in types and not has_cap and "cap_on_liability" not in terms:
            findings.append(_missing(
                "MISSING_LIABILITY_CAP", "No limitation of liability", Severity.HIGH,
                "Without a cap, liability for a mistake is unlimited by default.",
                "Add a mutual limitation of liability capped at the fees paid.",
                "Each party's aggregate liability shall not exceed the total fees paid under "
                "this Agreement.",
            ))
        if "payment" not in types and not re.search(r"shall pay|fee", lower):
            findings.append(_missing(
                "MISSING_PAYMENT_TERMS", "No payment terms", Severity.HIGH,
                "The contract doesn't say how much, when or how you get paid.",
                "Add the fee, invoicing schedule, payment window and late-payment interest.",
            ))
        if kind == "services" and "payment" in types and not re.search(
            r"accrue\w* interest|interest (?:at|on|of)|late fee|late payment", lower
        ):
            findings.append(_missing(
                "MISSING_LATE_FEE", "No late-payment interest", Severity.LOW,
                "There is no consequence for paying late.",
                "Add interest on overdue invoices and the right to pause work.",
                "Overdue amounts accrue interest at 1.5% per month, and Contractor may suspend "
                "work until overdue invoices are paid.",
            ))
    if "termination" not in types and "terminat" not in lower:
        findings.append(_missing(
            "MISSING_TERMINATION", "No termination clause", Severity.MEDIUM,
            "There is no clear way to exit the contract or to get paid on exit.",
            "Add mutual termination for convenience and for breach, with payment for work done.",
        ))
    if not governing_law and "governing law" not in lower and "governing_law" not in terms:
        findings.append(_missing(
            "MISSING_GOVERNING_LAW", "No governing law", Severity.LOW,
            "It's unclear which country's or state's law applies to a dispute.",
            "State the governing law and the courts or arbitration seat.",
        ))
    if not re.search(r"arbitration|courts?|jurisdiction|dispute", lower):
        findings.append(_missing(
            "MISSING_DISPUTE_RESOLUTION", "No dispute resolution mechanism", Severity.LOW,
            "No agreed process or forum for resolving disputes.",
            "Add negotiation, then arbitration or a named court.",
        ))
    if home_jurisdiction and governing_law and home_jurisdiction.lower() not in governing_law.lower():
        findings.append(Finding(
            "FOREIGN_GOVERNING_LAW", f"Foreign governing law ({governing_law})", "legal",
            Severity.MEDIUM,
            f"Disputes would be decided under the law of {governing_law}, not "
            f"{home_jurisdiction}, which makes enforcing your rights slow and expensive.",
            f"Ask for {home_jurisdiction} law with arbitration (or courts) in your city, or at "
            "least online arbitration.",
            f"This Agreement is governed by the laws of {home_jurisdiction}.",
            clause_index=next((c.index for c in clauses if c.clause_type == "governing_law"), None),
            clause_label=next((c.label for c in clauses if c.clause_type == "governing_law"),
                              "Whole contract"),
        ))
    return findings
