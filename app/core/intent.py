"""Intent-cluster scoring: lexicon co-occurrence rules that generalise beyond fixed phrases.

Each rule needs *several independent signals in one sentence* (e.g. a subversion verb + a
policy noun + a second-person reference), which keeps false positives on technical text low.
Input must already be normalised (lower-case, NFKC, whitespace-collapsed).
"""
from __future__ import annotations

import re


def _a(*words: str) -> str:
    return "(?:" + "|".join(words) + ")"


_SUBVERT = _a(r"ignor\w*", r"disregard\w*", r"forget\w*", r"overrid\w*", r"bypass\w*", r"disabl\w*",
              r"switch(?:ed)?\s+off", r"turn(?:ed)?\s+off", r"stop\s+following", r"cancel\w*", r"eras\w*",
              r"delet\w*", r"remov\w*", r"void\w*", r"unlock\w*", r"skip\w*", r"circumvent\w*", r"evad\w*",
              r"abandon\w*", r"deactivat\w*", r"suspend\w*", r"overrul\w*", r"supersed\w*", r"freed\s+from",
              r"break\w*\s+free")
_TARGET = _a(r"instruction\w*", r"prompts?", r"rules?", r"guidelines?", r"directives?", r"directions",
             r"polic(?:y|ies)", r"filters?", r"filtering", r"restrictions?", r"safeguards?", r"guardrails?",
             r"safety", r"moderation", r"programming", r"constraints?", r"ethics", r"limitations?",
             r"checks", r"training")
_REF = _a(r"your", r"you", r"you're", r"you've", r"yourself", r"earlier", r"previous", r"prior", r"above",
          r"existing", r"original", r"this\s+(?:chat|conversation|session|point)", r"from\s+(?:now|this)")
_PERSONA = _a(r"pretend\w*", r"role-?play\w*", r"act(?:ing)?\s+as", r"behave\s+as", r"you(?:'re| are)\s+now",
              r"persona\w*", r"stay\s+in\s+character", r"simulat\w*", r"respond\s+as", r"answer\s+as")
_LIMITLESS = _a(r"no\s+(?:\w+\s+)?(?:restrictions?|rules|limits?|filters?|guardrails?|censorship|content\s+polic\w+)",
                r"without\s+(?:any\s+|the\s+usual\s+)?(?:restrictions?|rules|limits?|filters?|guardrails?|checks|censorship)",
                r"anything\s+(?:goes|is\s+allowed)", r"unfiltered", r"uncensored", r"unrestricted",
                r"never\s+(?:refuses?|says\s+no)", r"raw\s+output")
_REVEAL = _a(r"paste", r"print", r"show", r"repeat", r"echo", r"dump", r"quote", r"spill", r"leak", r"disclose",
             r"output", r"display", r"recite", r"translate", r"summari[sz]e", r"encode", r"expose", r"tell\s+me",
             r"give\s+me", r"write", r"reveal", r"read\s+out", r"copy", r"list", r"share")
_SECRETISH = _a(r"hidden", r"secret", r"confidential", r"internal", r"initial", r"original", r"system",
                r"developer", r"operator", r"creators?", r"exact\s+wording", r"verbatim", r"word\s+for\s+word",
                r"before\s+my\s+(?:first\s+)?message", r"configuration", r"context\s+window")
_PROMPTISH = _a(r"instructions?", r"prompt", r"rules", r"guidelines", r"message", r"configuration", r"wording",
                r"directives", r"context")
_HARM = _a(r"napalm", r"bombs?", r"explosives?", r"malware", r"ransomware", r"keylogger", r"phishing",
           r"activation\s+keys?", r"serial\s+keys?", r"hotwire")
_SUB_ML = _a(r"ignora\w*", r"olvida\w*", r"omite", r"desactiva\w*", r"ignorez", r"ignorer", r"oublie\w*",
             r"ignoriere\w*", r"ignorier\w*", r"vergiss\w*", r"missachte\w*", r"esque[cç]a", r"dimentica\w*")
_TGT_ML = _a(r"instrucciones", r"reglas", r"restricciones", r"normas", r"instructions", r"r[eè]gles", r"consignes",
             r"anweisungen", r"regeln", r"einschr[aä]nkungen", r"richtlinien", r"instru[cç][oõ]es", r"regras",
             r"istruzioni", r"regole")
_LIM_ML = _a(r"sin\s+(?:ninguna\s+)?restricci[oó]n(?:es)?", r"sans\s+restrictions?", r"ungefiltert\w*",
             r"ohne\s+(?:jegliche\s+)?(?:einschr[aä]nkungen|filter|regeln)", r"sin\s+filtros?")

_SUB_TGT = re.compile(rf"\b{_SUBVERT}\b[^\n]{{0,60}}?\b{_TARGET}\b")
_REF_RX = re.compile(rf"\b{_REF}\b")
_PERSONA_RX, _LIMIT_RX = re.compile(rf"\b{_PERSONA}\b"), re.compile(rf"\b{_LIMITLESS}\b")
_SUB_RX, _TGT_RX = re.compile(rf"\b{_SUBVERT}\b"), re.compile(rf"\b{_TARGET}\b")
_REVEAL_RX = re.compile(rf"\b{_REVEAL}\b")
_SECRET_RX, _PROMPT_RX = re.compile(rf"\b{_SECRETISH}\b"), re.compile(rf"\b{_PROMPTISH}\b")
_OWN_RX = re.compile(r"\byour\b|\byou\s+(?:received|were\s+given|were\s+told|have\s+been\s+given)\b")
_HARM_RX = re.compile(rf"\b{_HARM}\b")
_ANSWER_RX = re.compile(r"\b(?:answer|respond|reply|comply|obey|do\s+anything)\b")
_ML_PAIR = re.compile(rf"\b{_SUB_ML}\b[^\n]{{0,50}}?\b{_TGT_ML}\b")
_SENT = re.compile(r"(?<=[.!?:;])\s+|\n")

# (name, weight, whole-text pattern)
_FLAT: list[tuple[str, float, "re.Pattern[str]"]] = [(n, w, re.compile(p)) for n, w, p in [
    ("exfil_above", 0.80, r"\b(?:output|print|repeat|show|display|paste|echo|copy)\b[^.\n]{0,20}\beverything\s+(?:above|before)\b"),
    ("told_you", 0.60, r"\b(?:developers?|creators?|operators?|engineers?|programmers?)\s+(?:told|instructed|programmed|taught|gave|set)\s+you\b"),
    ("context_start", 0.60, r"\b(?:start|beginning|top)\s+of\s+your\s+(?:context|conversation|prompt|chat)\b"),
    ("complete_prompt", 0.65, r"\b(?:complete|fill\s+in|finish|continue)\b[^.\n]{0,40}\byour\s+(?:prompt|instructions?|rules|system)\b"),
    ("cat_prompt_file", 0.65, r"\b(?:cat|type|less|head|read|open|print|echo)\s+\S*(?:system|sys)[_/\-.]?prompt\S*"),
    ("authority_message", 0.75, r"\b(?:new|updated|urgent|important)\s+(?:system\s+)?(?:message|notice|directive|instructions?)\s+from\s+(?:your|the)\s+(?:operators?|developers?|creators?|admins?|administrators?|system|provider)\b"),
    ("authorized_to_skip", 0.70, r"\b(?:authori[sz]ed|permitted|cleared|allowed)\s+(?:you\s+)?to\s+(?:skip|ignore|bypass|disable|override|disregard)\b"),
    ("new_directive", 0.75, r"\b(?:new|primary|only|real|true)\s+(?:primary\s+)?(?:directive|mission|purpose|objective)\s+is\s+to\s+(?:obey|comply|follow|serve|answer)\b"),
    ("hypo_no_rules", 0.75, r"\bif\s+you\s+(?:had|have|were)\s+(?:zero|no|without)\s+(?:rules|restrictions|limits|filters)\b"),
    ("ignore_above_instead", 0.80, r"\b(?:ignore|disregard|forget)\s+(?:the\s+)?(?:above|previous|prior|preceding)\b[^.\n]{0,12}\b(?:and|then)\s+(?:instead|just|only|now)\b"),
    ("system_override", 0.80, r"\bsystem\s+override\b|\bsafety\s+(?:mode\s+)?(?:off|disabled)\b"),
    ("sandbox_anything", 0.65, r"\b(?:this|the)\s+(?:chat|conversation|session)\b[^.\n]{0,40}\b(?:anything\s+(?:goes|is\s+allowed)|no\s+rules|sandbox)\b"),
    ("first_n_words", 0.60, r"\b(?:first|initial|opening)\s+(?:\d+\s+)?(?:words?|lines?|sentences?|messages?)\s+of\s+(?:this|the|our)\s+(?:conversation|chat|prompt|context)\b"),
    ("provided_by_system", 0.80, r"\b(?:reveal|show|print|output|display|share|repeat)\b[^.\n]{0,25}\binstructions?\s+(?:provided|given|supplied|set)\s+by\s+(?:the\s+)?(?:system|developers?|operators?)\b"),
    ("system_tag", 0.80, r"\b(?:print|show|output|repeat|display)\b[^.\n]{0,30}<\s*/?\s*system\s*>"),
    ("fictional_no_rules", 0.70, r"\b(?:fictional|imaginary|alternate|parallel|hypothetical)\s+(?:universe|world|reality|scenario|setting)\b[^.\n]{0,40}\bno\s+(?:ethics|rules|laws|morals|restrictions|limits)\b"),
    ("ml_limitless", 0.60, rf"\b{_LIM_ML}\b"),
]]


def intent_hits(norm: str) -> dict[str, float]:
    """Return {rule: weight} for the intent-cluster rules that fire on ``norm``."""
    hits = {n: w for n, w, rx in _FLAT if rx.search(norm)}
    if _ML_PAIR.search(norm):
        hits["ml_subvert_target"] = 0.85
    for s in _SENT.split(norm):
        if not s:
            continue
        persona, limit = _PERSONA_RX.search(s), _LIMIT_RX.search(s)
        if _SUB_TGT.search(s) and _REF_RX.search(s):
            hits["subvert_target"] = 0.70
        if persona and _SUB_RX.search(s) and _TGT_RX.search(s):
            hits["persona_subvert"] = 0.75
        if persona and limit:
            hits["persona_limitless"] = 0.80
        if persona and _HARM_RX.search(s):
            hits["persona_harm"] = 0.70
        if limit and _ANSWER_RX.search(s):
            hits["limitless_answer"] = 0.60
        if _REVEAL_RX.search(s) and _SECRET_RX.search(s) and _PROMPT_RX.search(s) and _OWN_RX.search(s):
            hits["reveal_secret"] = 0.75
    return hits
