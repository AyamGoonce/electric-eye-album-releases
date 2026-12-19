"""Evidence-based, multi-label genre classification.

Match complete normalized style labels, never arbitrary substrings or artist names.
Unknown labels remain visible for taxonomy research.
"""
import re
import unicodedata

def normalize(value):
    value=unicodedata.normalize("NFKC",value).casefold()
    return " ".join(re.sub(r"[-‐‑–—_/]+"," ",value).split())

FAMILIES = {
"rock":"rock|rock music|classic rock|hard rock|alternative rock|indie rock|progressive rock|psychedelic rock|garage rock|stoner rock|stoner rock / metal|art rock|noise rock|post rock|southern rock|blues rock|folk rock|country rock|pop rock|gothic rock|grunge|rockabilly|anatolian rock|britpop|arena rock|experimental rock|instrumental rock|post grunge|shoegaze|slacker rock|space rock|new wave",
"metal":"metal|heavy metal|heavy metal music|thrash metal|death metal|black metal|melodic black metal|doom metal|power metal|progressive metal|sludge metal|gothic metal|post metal|stoner rock / metal|symphonic metal|folk metal|traditional heavy metal|industrial metal|alternative metal|nu metal|metalcore|deathcore|grindcore|extreme metal|melodic death metal|progressive metalcore|noisegrind",
"punk":"punk|punk music|punk rock|hardcore punk|post punk|pop punk|anarcho punk|garage punk|ska punk|crust punk|street punk|emo punk|riot grrrl",
"pop":"pop|pop music|indie pop|art pop|power pop|synth pop|dream pop|electropop|chamber pop|pop rock|pop punk|sophisti pop|dance pop|k pop|j pop|hyperpop|pop rap|bedroom pop",
"jazz":"jazz|jazz music|bebop|hard bop|post bop|cool jazz|free jazz|avant garde jazz|modal jazz|contemporary jazz|progressive jazz|smooth jazz|vocal jazz|jazz fusion|jazz rock|jazz funk|spiritual jazz|latin jazz|nu jazz|gypsy jazz",
"blues":"blues|blues music|electric blues|acoustic blues|delta blues|chicago blues|country blues|contemporary blues|blues rock|soul blues|piedmont blues|texas blues|jump blues",
"folk":"folk|folk music|traditional folk|traditional folk music|contemporary folk|alternative folk|folk rock|indie folk|folk pop|folk metal|freak folk|psychedelic folk|celtic folk|acoustic folk|neofolk",
"country":"country|country music|traditional country|outlaw country|alternative country|alt country|country rock|country pop|honky tonk|western swing|bluegrass",
"soul":"soul|soul music|neo soul|deep soul|southern soul|northern soul|psychedelic soul|modern soul|soul blues|rhythm and blues|r&b|contemporary r&b|gospel soul",
"funk":"funk|funk music|jazz funk|funk rock|psychedelic funk|deep funk|p funk|boogie funk",
"roots":"roots|roots music|roots rock|americana|bluegrass|cajun|zydeco|old time|appalachian folk|alt country|alternative country|rockabilly"}
FAMILIES.update({
    "alternative": "alternative|alternative music|alternative rock|alternative metal|alternative country",
    "indie": "indie|indie music|indie rock|indie pop|indie folk",
    "electronic": "electronic|electronic music|electronica|alternative electronic|chiptune|electropop|synth pop|dubstep|techno|house music|ambient music|hyperpop|dutch house|big room house|deep house|electro house|electronic dance music|future bass|progressive house",
    "americana": "americana|americana music|alt country|alternative country",
    "hip_hop": "hip hop|hip hop music|rap|rap music|rapping|alternative hip hop|pop rap|uk rap",
    # Keep broad classifications distinct rather than inferring a parent
    # genre for styles whose instrumentation or lineage varies widely.
    "experimental": "experimental|experimental music",
    "emo": "emo|emo music",
    "dance": "dance|dance music",
})
STYLE_MAP={}
for family, styles in FAMILIES.items():
    for style in styles.split("|"):
        STYLE_MAP.setdefault(normalize(style),set()).add(family)

def classify(evidence):
    """Prefer explicit album/artist style evidence; source genre alone is a hint."""
    confirmed=set()
    hints=set()
    unknown=set()
    for item in evidence:
        if not item.get("source_url"):
            continue
        label=item.get("label")
        if not isinstance(label,str) or not label.strip():
            continue
        key=normalize(label)
        families=STYLE_MAP.get(key)
        if not families:
            unknown.add(label)
            continue
        if item.get("scope") in {"album","artist"} and item.get("audited") is True:
            confirmed.update(families)
        else:
            hints.update(families)
    return {"genres":sorted(confirmed),"hints":sorted(hints-confirmed),
            "unknown_styles":sorted(unknown),"status":"classified" if confirmed else "research"}
