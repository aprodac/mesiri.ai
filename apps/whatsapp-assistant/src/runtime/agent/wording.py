"""The code's own sentences, in the sender's language (request 143).

Every fixed line the assistant sends without the model (a report sent, a module
switched off, a question the code asks) is written here once per language and
picked by ``say``. A line missing for a language falls back to English, so a new
key never breaks a reply; a test checks every key has every language.

The language is the message's own when it says (``language_of``); a message that
cannot tell ("ok", "20", a tap) takes the sender's ``usual`` language, the one
their recent messages were in, so a Manglish sender's "ok thanks" is answered in
Manglish, not English.
"""

from __future__ import annotations

import re

from .prompt import preferred_language, reply_language

LANGUAGES = ("english", "manglish", "malayalam", "hindi", "hinglish")


#: Words that say nothing about a language: an acknowledgement ("ok thanks", "👍")
#: is answered in the sender's usual language, not in English for its English words.
_ACK = frozenset(
    "ok okay okey k kk fine thanks thank thanku thankyou thx tnx ty you done good great nice cool yes no "
    "hmm hm noted right alright super".split()
)


def usual_from(language: str | None, script: str | None) -> str | None:
    """The sender's remembered language (``UserLanguageStore`` profile: a name like
    "Malayalam" and "latin" / "native") as one of ``LANGUAGES``; None when English or
    not known."""
    name = str(language or "").strip().lower()
    latin = str(script or "").strip().lower() == "latin"
    if name in ("malayalam", "ml"):
        return "manglish" if latin else "malayalam"
    if name in ("hindi", "hi"):
        return "hinglish" if latin else "hindi"
    return None


def _no_words_of_its_own(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", (text or "").lower())
    return not words or all(w in _ACK for w in words)


def decide(text: str, usual: str | None = None) -> str | None:
    """THE reply language of a turn, decided once: the message's own when it tells
    (its script, Manglish or Hinglish words, plain English), else the sender's
    usual one. None when neither tells (then nothing is forced). Live 29 Oct: the
    language the sender set (``set_reply_language``) wins over both."""
    if preferred_language.get() in LANGUAGES:
        return str(preferred_language.get())
    if _no_words_of_its_own(text) and usual in LANGUAGES:
        return str(usual)
    found = reply_language(text or "")
    if found in LANGUAGES:
        return found
    if found is None and usual in LANGUAGES:
        return str(usual)
    return None


def language_of(text: str, usual: str | None = None) -> str:
    """The language of a code-made line for ``text``: one of ``LANGUAGES``."""
    return decide(text, usual) or "english"


#: A day in each language: "of" (the report OF the day) and "on" (saved ON it).
_DAY = {
    "english": {"of_today": "today", "of": "{d}", "on_today": "today", "on": "for {d}"},
    "manglish": {"of_today": "Innathe", "of": "{d}-inte", "on_today": "Innu", "on": "{d}-nu"},
    "malayalam": {"of_today": "ഇന്നത്തെ", "of": "{d}-ലെ", "on_today": "ഇന്ന്", "on": "{d}-ന്"},
    "hindi": {"of_today": "आज की", "of": "{d} की", "on_today": "आज", "on": "{d} को"},
    "hinglish": {"of_today": "Aaj ki", "of": "{d} ki", "on_today": "Aaj", "on": "{d} ko"},
}


def day_words(day: object, today: object, language: str) -> dict[str, str]:
    """``of_day`` and ``on_day`` for ``say``: "today" or "28 Oct", in the language."""
    forms = _DAY.get(language, _DAY["english"])
    if day == today:
        return {"of_day": forms["of_today"], "on_day": forms["on_today"]}
    shown = f"{day:%d %b}".lstrip("0")  # type: ignore[str-format]
    if getattr(day, "year", None) != getattr(today, "year", None):
        shown = f"{day:%d %b %Y}".lstrip("0")  # type: ignore[str-format]
    return {"of_day": forms["of"].format(d=shown), "on_day": forms["on"].format(d=shown)}


LINES: dict[str, dict[str, str]] = {
    # -- the DPR request (request 143, phase 2) --------------------------------
    "report.confirmed": {
        "english": "Here is the DPR for {of_day}{at}.",
        "manglish": "{of_day} DPR{at} ithaa.",
        "malayalam": "{of_day} DPR{at} ഇതാ.",
        "hindi": "{of_day} DPR{at} यह है.",
        "hinglish": "{of_day} DPR{at} yeh hai.",
    },
    "report.draft": {
        "english": "Here is the draft report for {of_day}{at}, from what is saved so far. Not confirmed yet.",
        "manglish": "{of_day} draft report{at} ithaa, ithuvare save cheythathil ninnu. Confirm aayittilla.",
        "malayalam": "{of_day} ഡ്രാഫ്റ്റ് റിപ്പോർട്ട്{at} ഇതാ, ഇതുവരെ സേവ് ചെയ്തതിൽ നിന്ന്. സ്ഥിരീകരിച്ചിട്ടില്ല.",
        "hindi": "{of_day} ड्राफ्ट रिपोर्ट{at} यह है, अब तक सेव की गई जानकारी से. अभी कन्फर्म नहीं है.",
        "hinglish": "{of_day} draft report{at} yeh hai, ab tak save kiye gaye se. Abhi confirm nahi hai.",
    },
    "report.many": {
        "english": "Here are the reports for {of_day}, one per site: {sites}.",
        "manglish": "{of_day} report ithaa, oro site-num onnu: {sites}.",
        "malayalam": "{of_day} റിപ്പോർട്ടുകൾ ഇതാ, ഓരോ സൈറ്റിനും ഒന്ന്: {sites}.",
        "hindi": "{of_day} रिपोर्ट यह हैं, हर साइट की एक: {sites}.",
        "hinglish": "{of_day} reports yeh hain, har site ki ek: {sites}.",
    },
    "report.nothing": {
        "english": "Nothing is saved {on_day}{at} yet, so there is no report.",
        "manglish": "{on_day}{at} onnum save cheythittilla, athukondu report illa.",
        "malayalam": "{on_day}{at} ഒന്നും സേവ് ചെയ്തിട്ടില്ല, അതുകൊണ്ട് റിപ്പോർട്ട് ഇല്ല.",
        "hindi": "{on_day}{at} अभी कुछ सेव नहीं है, इसलिए रिपोर्ट नहीं है.",
        "hinglish": "{on_day}{at} abhi kuch save nahi hai, isliye report nahi hai.",
    },
    "report.bad_date": {
        "english": 'Which day\'s report do you want? Say "yesterday" or a date like 12 Oct.',
        "manglish": 'Ethu divasathe report venam? "innale" allenkil 12 Oct pole oru date parayu.',
        "malayalam": 'ഏത് ദിവസത്തെ റിപ്പോർട്ട് വേണം? "ഇന്നലെ" അല്ലെങ്കിൽ 12 Oct പോലെ ഒരു തീയതി പറയൂ.',
        "hindi": 'किस दिन की रिपोर्ट चाहिए? "कल" या 12 Oct जैसी तारीख बताइए.',
        "hinglish": 'Kis din ki report chahiye? "kal" ya 12 Oct jaisi date batayein.',
    },
    "report.failed": {
        "english": "Couldn't make the report just now, please ask again in a few minutes.",
        "manglish": "Report ippo undaakkan pattiyilla, kurachu kazhinju veendum chodikku.",
        "malayalam": "റിപ്പോർട്ട് ഇപ്പോൾ ഉണ്ടാക്കാൻ കഴിഞ്ഞില്ല, കുറച്ച് കഴിഞ്ഞ് വീണ്ടും ചോദിക്കൂ.",
        "hindi": "रिपोर्ट अभी नहीं बन सकी, कुछ मिनट बाद फिर पूछें.",
        "hinglish": "Report abhi nahi ban saki, kuch minute baad phir poochein.",
    },
    "report.not_sent": {
        "english": "Sorry, the PDF didn't go through. Please ask again in a minute.",
        "manglish": "Sorry, PDF poyilla. Oru minute kazhinju veendum chodikku.",
        "malayalam": "ക്ഷമിക്കണം, PDF പോയില്ല. ഒരു മിനിറ്റ് കഴിഞ്ഞ് വീണ്ടും ചോദിക്കൂ.",
        "hindi": "माफ़ कीजिए, PDF नहीं गई. एक मिनट बाद फिर पूछें.",
        "hinglish": "Sorry, PDF nahi gayi. Ek minute baad phir poochein.",
    },
    "report.with_card": {
        "english": "The report so far is attached; the items above join it once you tap Save.",
        "manglish": "Ithuvareyulla report koode und; mukalile items Save tap cheythaal athil cherum.",
        "malayalam": "ഇതുവരെയുള്ള റിപ്പോർട്ട് കൂടെയുണ്ട്; മുകളിലെ ഇനങ്ങൾ Save അമർത്തിയാൽ അതിൽ ചേരും.",
        "hindi": "अब तक की रिपोर्ट साथ है; ऊपर की चीज़ें Save दबाने पर उसमें जुड़ेंगी.",
        "hinglish": "Ab tak ki report saath hai; upar ke items Save dabane par usmein judenge.",
    },
    # -- the check layer (request 143, phase 3) --------------------------------
    "check.labour_many": {
        "english": "{workers} workers? This site usually has about {usual}.",
        "manglish": "{workers} per aano? Ee site-il saadharana {usual} okke aanu.",
        "malayalam": "{workers} പേരോ? ഈ സൈറ്റിൽ സാധാരണ {usual} ഓളം ആണ്.",
        "hindi": "{workers} मज़दूर? इस साइट पर आमतौर पर लगभग {usual} होते हैं.",
        "hinglish": "{workers} workers? Is site par aam taur par {usual} ke aas paas hote hain.",
    },
    "check.labour_new": {
        "english": "{workers} workers in one day, is that right?",
        "manglish": "Oru divasam {workers} per, shariyaano?",
        "malayalam": "ഒരു ദിവസം {workers} പേർ, ശരിയാണോ?",
        "hindi": "एक दिन में {workers} मज़दूर, सही है?",
        "hinglish": "Ek din mein {workers} workers, sahi hai?",
    },
    "check.percent_over": {
        "english": "{percent}% is above 100%. Is that right?",
        "manglish": "{percent}% 100%-il kooduthal aanu. Shariyaano?",
        "malayalam": "{percent}% 100%-ൽ കൂടുതലാണ്. ശരിയാണോ?",
        "hindi": "{percent}% तो 100% से ज़्यादा है. सही है?",
        "hinglish": "{percent}% to 100% se zyada hai. Sahi hai?",
    },
    "check.percent_down": {
        "english": "{work} went down: {before}% was saved, now {percent}%. Is that right?",
        "manglish": "{work} kuranju: munpu {before}% save cheythirunnu, ippo {percent}%. Shariyaano?",
        "malayalam": "{work} കുറഞ്ഞു: മുമ്പ് {before}% സേവ് ചെയ്തിരുന്നു, ഇപ്പോൾ {percent}%. ശരിയാണോ?",
        "hindi": "{work} कम हो गया: पहले {before}% सेव था, अब {percent}%. सही है?",
        "hinglish": "{work} kam ho gaya: pehle {before}% save tha, ab {percent}%. Sahi hai?",
    },
    "check.more_than_stock": {
        "english": "{used} {unit} used, but the site has {stock} {unit} in stock. Is that right?",
        "manglish": "{used} {unit} use cheythu, pakshe site-il {stock} {unit} maathrame stock ullu. Shariyaano?",
        "malayalam": "{used} {unit} ഉപയോഗിച്ചു, പക്ഷേ സൈറ്റിൽ {stock} {unit} മാത്രമേ സ്റ്റോക്കുള്ളൂ. ശരിയാണോ?",
        "hindi": "{used} {unit} इस्तेमाल हुआ, पर साइट पर {stock} {unit} ही स्टॉक है. सही है?",
        "hinglish": "{used} {unit} use hua, par site par {stock} {unit} hi stock hai. Sahi hai?",
    },
    "check.future_date": {
        "english": "📅 Bill date {day}? Today is {today}.",
        "manglish": "📅 {day} ennaanu, athu innathe kazhinjulla date aanu. Innathe ({today}) aayi save cheyyatte?",
        "malayalam": "📅 {day} എന്നാണ്, അത് ഇന്നത്തേതിന് ശേഷമുള്ള തീയതിയാണ്. ഇന്നത്തെ ({today}) തീയതിയിൽ സേവ് ചെയ്യട്ടെ?",
        "hindi": "📅 इसमें {day} लिखा है, जो आज के बाद की तारीख है. आज ({today}) की तारीख में सेव करें?",
        "hinglish": "📅 Ismein {day} likha hai, jo aaj ke baad ki date hai. Aaj ({today}) ki date mein save karein?",
    },
    "check.already_saved": {
        "english": "already saved at {time}. Save again?",
        "manglish": "{time}-nu save aayi. Veendum save cheyyano?",
        "malayalam": "{time}-ന് സേവ് ആയി. വീണ്ടും സേവ് ചെയ്യണോ?",
        "hindi": "{time} पर सेव हो चुका. फिर से सेव करें?",
        "hinglish": "{time} par save ho chuka. Phir se save karein?",
    },
    # -- request 198: a Save the system failed under keeps the line and says what to tap --
    "save.failed_retry": {
        "english": "Nothing was saved. {line} is still here: something went wrong on our side. Tap Save to try again, or Cancel.",
        "manglish": "Onnum save aayilla. {line} ivide thanne und: nammude bhagath ninnu oru prashnam vannu. Veendum Save tap cheyyu, allenkil Cancel.",
        "malayalam": "ഒന്നും സേവ് ആയില്ല. {line} ഇവിടെ തന്നെയുണ്ട്: ഞങ്ങളുടെ ഭാഗത്ത് ഒരു പ്രശ്നം വന്നു. വീണ്ടും Save അമർത്തുക, അല്ലെങ്കിൽ Cancel.",
        "hindi": "कुछ सेव नहीं हुआ. {line} यहीं है: हमारी तरफ़ से कोई गड़बड़ हुई. फिर से Save दबाएं, या Cancel.",
        "hinglish": "Kuch save nahi hua. {line} yahin hai: hamari taraf se kuch gadbad hui. Phir se Save dabaiye, ya Cancel.",
    },
    "check.change_date": {
        "english": "Okay, {line} is off the list. Send it again with the right date.",
        "manglish": "Sheri, {line} list-il ninnu maatti. Shariyaaya date koode ayakku.",
        "malayalam": "ശരി, {line} ലിസ്റ്റിൽ നിന്ന് മാറ്റി. ശരിയായ തീയതിയോടെ വീണ്ടും അയക്കൂ.",
        "hindi": "ठीक है, {line} लिस्ट से हटा दिया. सही तारीख के साथ फिर भेजें.",
        "hinglish": "Theek hai, {line} list se hata diya. Sahi date ke saath phir bhejein.",
    },
    "check.removed_repeat": {
        "english": "Okay, not saved twice: {line} stays saved once.",
        "manglish": "Sheri, randu thavana save cheyyilla: {line} oru thavana save aayittund.",
        "malayalam": "ശരി, രണ്ടു തവണ സേവ് ചെയ്യില്ല: {line} ഒരു തവണ സേവ് ആയിട്ടുണ്ട്.",
        "hindi": "ठीक है, दो बार सेव नहीं होगा: {line} एक बार सेव है.",
        "hinglish": "Theek hai, do baar save nahi hoga: {line} ek baar save hai.",
    },
    # -- request 162: a removal correction and a tap on an old card, in their language --
    "remove.done": {
        "english": "👍 Okay, {line} is off the list.",
        "manglish": "👍 Sheri, {line} list-il ninnu maattiyittund.",
        "malayalam": "👍 ശരി, {line} ലിസ്റ്റിൽ നിന്ന് മാറ്റി.",
        "hindi": "👍 ठीक है, {line} लिस्ट से हटा दिया.",
        "hinglish": "👍 Theek hai, {line} list se hata diya.",
    },
    "remove.rebuilt": {
        "english": "👍 Okay, without {line}. Here is what's left, tap Save if it's right:",
        "manglish": "👍 Sheri, {line} illathe. Baakki ithaanu, sheriyaanenkil Save tap cheyyu:",
        "malayalam": "👍 ശരി, {line} ഒഴികെ. ബാക്കി ഇതാണ്, ശരിയാണെങ്കിൽ Save അമർത്തുക:",
        "hindi": "👍 ठीक है, {line} के बिना. बाकी यह है, सही हो तो Save दबाएँ:",
        "hinglish": "👍 Theek hai, {line} ke bina. Baaki yeh hai, sahi ho to Save dabayein:",
    },
    "remove.empty": {
        "english": "👍 Okay, {line} is off, and nothing is left on the list. Nothing was saved.",
        "manglish": "👍 Sheri, {line} maattiyittund, list-il onnum baakkiyilla. Onnum save aayittilla.",
        "malayalam": "👍 ശരി, {line} മാറ്റി, ലിസ്റ്റിൽ ഒന്നും ബാക്കിയില്ല. ഒന്നും സേവ് ആയിട്ടില്ല.",
        "hindi": "👍 ठीक है, {line} हटा दिया, लिस्ट पर कुछ नहीं बचा. कुछ सेव नहीं हुआ.",
        "hinglish": "👍 Theek hai, {line} hata diya, list par kuch nahi bacha. Kuch save nahi hua.",
    },
    "tap.old_card": {
        "english": "That one was already cancelled. Here's what I have now:",
        "manglish": "Athu munpe cancel cheythirunnu. Ippol ullath ithaanu:",
        "malayalam": "അത് നേരത്തെ ക്യാൻസൽ ചെയ്തിരുന്നു. ഇപ്പോൾ ഉള്ളത് ഇതാണ്:",
        "hindi": "वह पहले ही कैंसल हो चुका था. अभी यह है:",
        "hinglish": "Woh pehle hi cancel ho chuka tha. Abhi yeh hai:",
    },
    "tap.nothing_open": {
        "english": "That one was already cancelled, and nothing is open now. Nothing was saved. Send it again whenever you're ready.",
        "manglish": "Athu munpe cancel cheythirunnu, ippol onnum open alla. Onnum save aayittilla. Ready aakumbol veendum ayakku.",
        "malayalam": "അത് നേരത്തെ ക്യാൻസൽ ചെയ്തിരുന്നു, ഇപ്പോൾ ഒന്നും തുറന്നിട്ടില്ല. ഒന്നും സേവ് ആയിട്ടില്ല. തയ്യാറാകുമ്പോൾ വീണ്ടും അയക്കുക.",
        "hindi": "वह पहले ही कैंसल हो चुका था, अभी कुछ खुला नहीं है. कुछ सेव नहीं हुआ. तैयार हों तो फिर भेजें.",
        "hinglish": "Woh pehle hi cancel ho chuka tha, abhi kuch open nahi hai. Kuch save nahi hua. Ready ho to dobara bhejein.",
    },
    "cancel.rest": {
        "english": "❌ Cancelled the rest. Already saved: {saved}.",
        "manglish": "❌ Baakki cancel cheythu. Save aayath: {saved}.",
        "malayalam": "❌ ബാക്കി ക്യാൻസൽ ചെയ്തു. സേവ് ആയത്: {saved}.",
        "hindi": "❌ बाकी कैंसल किया. पहले से सेव है: {saved}.",
        "hinglish": "❌ Baaki cancel kiya. Pehle se save hai: {saved}.",
    },
    "check.change": {
        "english": "Okay, {line} is off the list. Send the right figure.",
        "manglish": "Sheri, {line} list-il ninnu maatti. Shariyaaya figure ayakku.",
        "malayalam": "ശരി, {line} ലിസ്റ്റിൽ നിന്ന് മാറ്റി. ശരിയായ കണക്ക് അയക്കൂ.",
        "hindi": "ठीक है, {line} लिस्ट से हटा दिया. सही आँकड़ा भेजें.",
        "hinglish": "Theek hai, {line} list se hata diya. Sahi figure bhejein.",
    },
    # -- a module the company has switched off (WA-07; request 143: in their language) --
    "module.off.admin": {
        "english": "{name} {verb} switched on for your company yet, so I didn't record this. Ask your admin to turn {pronoun} on.",
        "manglish": "{name} ningalude company-kku ippo on cheythittilla, athukondu ithu record cheythilla. Ningalude admin-inodu on aakkan parayu.",
        "malayalam": "{name} നിങ്ങളുടെ കമ്പനിക്ക് ഇതുവരെ ഓൺ ചെയ്തിട്ടില്ല, അതുകൊണ്ട് ഇത് രേഖപ്പെടുത്തിയില്ല. ഓൺ ആക്കാൻ നിങ്ങളുടെ അഡ്മിനോട് പറയൂ.",
        "hindi": "{name} आपकी कंपनी के लिए अभी चालू नहीं है, इसलिए यह दर्ज नहीं हुआ. अपने एडमिन से चालू करने को कहें.",
        "hinglish": "{name} aapki company ke liye abhi on nahi hai, isliye yeh record nahi hua. Apne admin se on karne ko kahein.",
    },
    "module.off.team": {
        "english": "{name} {verb} switched on for your company yet, so I didn't record this. Ask the Mesiri team to turn {pronoun} on.",
        "manglish": "{name} ningalude company-kku ippo on cheythittilla, athukondu ithu record cheythilla. Mesiri team-inodu on aakkan parayu.",
        "malayalam": "{name} നിങ്ങളുടെ കമ്പനിക്ക് ഇതുവരെ ഓൺ ചെയ്തിട്ടില്ല, അതുകൊണ്ട് ഇത് രേഖപ്പെടുത്തിയില്ല. ഓൺ ആക്കാൻ മെസിരി ടീമിനോട് പറയൂ.",
        "hindi": "{name} आपकी कंपनी के लिए अभी चालू नहीं है, इसलिए यह दर्ज नहीं हुआ. Mesiri टीम से चालू करने को कहें.",
        "hinglish": "{name} aapki company ke liye abhi on nahi hai, isliye yeh record nahi hua. Mesiri team se on karne ko kahein.",
    },
    # -- the "Received or used?" question (request 143: in their language, with Cancel) --
    "material.direction": {
        "english": "Did {what} come in, or was it used?",
        "manglish": "{what} vannatho, use cheythatho?",
        "malayalam": "{what} വന്നതോ, ഉപയോഗിച്ചതോ?",
        "hindi": "{what} आया या इस्तेमाल हुआ?",
        "hinglish": "{what} aaya ya use hua?",
    },
    "photo.purpose": {
        "english": "📷 What is this photo for?",
        "manglish": "📷 Ee photo enthinaanu?",
        "malayalam": "📷 ഈ ഫോട്ടോ എന്തിനാണ്?",
        "hindi": "📷 यह फोटो किसलिए है?",
        "hinglish": "📷 Yeh photo kis liye hai?",
    },
    "photo.waiting": {
        "english": "📷 {count} {noun} you sent are still waiting. What {is_are} for?",
        "manglish": "📷 Ningal ayacha {count} photo ippozhum kaathirikkunnu. Enthinaanu?",
        "malayalam": "📷 നിങ്ങൾ അയച്ച {count} ഫോട്ടോ ഇപ്പോഴും കാത്തിരിക്കുന്നു. എന്തിനാണ്?",
        "hindi": "📷 आपकी भेजी {count} फोटो अभी इंतज़ार में हैं. किसलिए हैं?",
        "hinglish": "📷 Aapki bheji {count} photo abhi wait kar rahi hain. Kis liye hain?",
    },
    "read.all_sites": {
        "english": "All your sites",
        "manglish": "Ningalude ellaa site-um",
        "malayalam": "നിങ്ങളുടെ എല്ലാ സൈറ്റുകളും",
        "hindi": "आपकी सभी साइट",
        "hinglish": "Aapki saari sites",
    },
    "material_request.not_built_card": {
        # Item 195: said under a card that HAS lines, so it never says "nothing was saved".
        "english": "Material requests aren't in Mesiri yet, so that part is not added below.",
        "manglish": "Material request ippo Mesiri-il illa, athukondu aa bhagam thazhe cherkkunnilla.",
        "malayalam": "മെറ്റീരിയൽ റിക്വസ്റ്റ് ഇപ്പോൾ Mesiri-യിൽ ഇല്ല, അതിനാൽ ആ ഭാഗം താഴെ ചേർക്കുന്നില്ല.",
        "hindi": "मटेरियल रिक्वेस्ट अभी Mesiri में नहीं है, इसलिए वह हिस्सा नीचे नहीं जोड़ा.",
        "hinglish": "Material request abhi Mesiri mein nahi hai, isliye woh hissa neeche nahi joda.",
    },
    "material_request.not_built": {
        "english": "Material requests aren't in Mesiri yet, so nothing was saved. To record what is on site, send what arrived or was used.",
        "manglish": "Material request ippo Mesiri-il illa, athukondu onnum save cheythilla. Site-il vanna / use cheytha material ayakku.",
        "malayalam": "മെറ്റീരിയൽ റിക്വസ്റ്റ് ഇപ്പോൾ Mesiri-യിൽ ഇല്ല, അതിനാൽ ഒന്നും സേവ് ചെയ്തില്ല.",
        "hindi": "मटेरियल रिक्वेस्ट अभी Mesiri में नहीं है, इसलिए कुछ सेव नहीं हुआ.",
        "hinglish": "Material request abhi Mesiri mein nahi hai, isliye kuch save nahi hua.",
    },
    "change.refused": {
        "english": "I couldn't change that line, so it stays as it is below. Tell me the new name or figure once more.",
        "manglish": "Aa line maattan pattiyilla, athu thazhe pazhayathu thanne. Puthiya peru/figure onnu koodi parayamo.",
        "malayalam": "ആ വരി മാറ്റാൻ കഴിഞ്ഞില്ല, താഴെ പഴയതുപോലെ തന്നെ. പുതിയ പേരോ കണക്കോ ഒന്നുകൂടി പറയാമോ.",
        "hindi": "वह लाइन बदली नहीं जा सकी, नीचे वह पहले जैसी ही है। नया नाम या आँकड़ा एक बार फिर बताइए।",
        "hinglish": "Woh line change nahi ho saki, neeche woh pehle jaisi hi hai. Naya naam ya figure ek baar phir batao.",
    },
    "v2.repeat_reply": {
        "english": "Sorry, that is what I just told you, so it is not what you need. Tell me again in a few words what you want and I will answer only that.",
        "manglish": "Sorry, ithu thanneyaanu njan ippo paranjathu, athu ningalkku venda ennu manasilaayi. Enthaanu venamennu chuttathil onnu koodi parayamo, njan athinu mathram marupadi tharam.",
        "malayalam": "ക്ഷമിക്കണം, ഞാൻ ഇപ്പോൾ പറഞ്ഞത് തന്നെയാണിത്, അത് നിങ്ങൾക്ക് വേണ്ടതല്ല. എന്താണ് വേണ്ടതെന്ന് ഒന്നുകൂടി ചുരുക്കി പറയാമോ, ഞാൻ അതിന് മാത്രം മറുപടി തരാം.",
        "hindi": "माफ़ कीजिए, यही मैंने अभी कहा था, यह आपको नहीं चाहिए। कृपया थोड़े शब्दों में फिर बताइए, मैं सिर्फ़ उसी का जवाब दूँगा।",
        "hinglish": "Sorry, yahi maine abhi bola tha, woh aapko nahi chahiye. Thode shabdon mein phir batao, main sirf usi ka jawab dunga.",
    },
    "voice.cant_hear": {
        "english": "I couldn't hear that clearly. Could you say it once more?",
        "manglish": "Shabdam vyakthamaayilla, onnu koodi parayamo?",
        "malayalam": "ശബ്ദം വ്യക്തമായില്ല, ഒന്നു കൂടി പറയാമോ?",
        "hindi": "आवाज़ साफ़ नहीं सुनाई दी, एक बार फिर बोलेंगे?",
        "hinglish": "Awaaz saaf nahi aayi, ek baar phir bolenge?",
    },
    "api.cancelled_why": {
        "english": "Cancelled. Nothing was saved. What was wrong? (one tap helps us fix it)",
        "manglish": "Cancel cheythu. Onnum save aayilla. Enthaanu thettiyathu? (oru tap mathi, njangal sheriyaakkaam)",
        "malayalam": "ക്യാൻസൽ ചെയ്തു. ഒന്നും സേവ് ആയില്ല. എന്താണ് തെറ്റിയത്? (ഒരു ടാപ്പ് മതി)",
        "hindi": "रद्द कर दिया। कुछ सेव नहीं हुआ। क्या गलत था? (एक टैप से हमें ठीक करने में मदद मिलेगी)",
        "hinglish": "Cancel kar diya. Kuch save nahi hua. Kya galat tha? (ek tap se humein theek karne mein madad milegi)",
    },
    "api.cancel_noted": {
        "english": "Thanks 👍 I've told the team. Send it again the right way and I'll get it ready.",
        "manglish": "Thanks 👍 Team-ne ariyichu. Sheriyaaya reethiyil onnu koodi ayakkoo, njan ready aakkaam.",
        "malayalam": "നന്ദി 👍 ടീമിനെ അറിയിച്ചു. ശരിയായി ഒന്നുകൂടി അയക്കൂ, ഞാൻ തയ്യാറാക്കാം.",
        "hindi": "धन्यवाद 👍 टीम को बता दिया। सही तरीके से फिर भेजिए, मैं तैयार कर दूँगा।",
        "hinglish": "Thanks 👍 Team ko bata diya. Sahi tarike se phir bhejiye, main ready kar dunga.",
    },
    # WA-208: the Edit button on a ready list. The Malayalam and Hindi lines are Claude's drafts, for the team
    # to correct.
    "api.edit_which": {
        "english": "Which line do you want to change?",
        "manglish": "Ethu line aanu maattendathu?",
        "malayalam": "ഏത് വരിയാണ് മാറ്റേണ്ടത്?",
        "hindi": "कौन सी लाइन बदलनी है?",
        "hinglish": "Kaunsi line badalni hai?",
    },
    "api.edit_pick": {
        "english": "Choose the line",
        "manglish": "Line choose cheyyu",
        "malayalam": "വരി തിരഞ്ഞെടുക്കൂ",
        "hindi": "लाइन चुनें",
        "hinglish": "Line chuniye",
    },
    "api.edit_ask": {
        "english": "What should *{item}* be? Send the right figure, typed or as a voice note.",
        "manglish": "*{item}*: sheriyaaya figure enthaanu? Type cheytho voice note aayo ayakkoo.",
        "malayalam": "*{item}*: ശരിയായ കണക്ക് എന്താണ്? ടൈപ്പ് ചെയ്തോ വോയ്സ് നോട്ട് ആയോ അയക്കൂ.",
        "hindi": "*{item}*: सही आँकड़ा क्या है? टाइप करके या वॉइस नोट से भेजिए।",
        "hinglish": "*{item}*: sahi figure kya hai? Type karke ya voice note se bhejiye.",
    },
    "api.cancel_other": {
        "english": "Thanks. What was wrong? Send it as a message or a voice note.",
        "manglish": "Thanks. Enthaanu thettiyathu? Message aayo voice note aayo ayakkoo.",
        "malayalam": "നന്ദി. എന്താണ് തെറ്റിയത്? മെസ്സേജ് ആയോ വോയ്സ് നോട്ട് ആയോ അയക്കൂ.",
        "hindi": "धन्यवाद। क्या गलत था? मैसेज या वॉइस नोट भेजिए।",
        "hinglish": "Thanks. Kya galat tha? Message ya voice note bhejiye.",
    },
    "api.feedback_ask": {
        "english": "Sorry 🙏 I've passed it to the team. How should it be instead? Send it as a message or a voice note; you'll see how it will look before it changes.",
        "manglish": "Sorry 🙏 Team-nu koduthu. Ithu engane aayirikkanam? Message aayo voice note aayo ayakkoo; maattunnathinu munpu ethu pole aakum ennu kaanikkaam.",
        "malayalam": "ക്ഷമിക്കണം 🙏 ടീമിന് കൊടുത്തു. ഇത് എങ്ങനെ ആയിരിക്കണം? മെസ്സേജ് ആയോ വോയ്സ് നോട്ട് ആയോ അയക്കൂ; മാറ്റുന്നതിനു മുൻപ് എങ്ങനെ ആകുമെന്ന് കാണിക്കാം.",
        "hindi": "माफ़ कीजिए 🙏 मैंने टीम को बता दिया है। इसे कैसा होना चाहिए? मैसेज या वॉइस नोट भेजिए; बदलने से पहले आपको दिखा देंगे कि यह कैसा दिखेगा।",
        "hinglish": "Sorry 🙏 Maine team ko bata diya. Ise kaisa hona chahiye? Message ya voice note bhejiye; badalne se pehle aapko dikha denge ki ye kaisa dikhega.",
    },
    # -- [219]: a project they already have (said by the code; never an offer to make another) --
    "api.project_exists": {
        "english": "{name} already exists ✅",
        "manglish": "{name} ippo thanne undu ✅",
        "malayalam": "{name} ഇപ്പോൾ തന്നെ ഉണ്ട് ✅",
        "hindi": "{name} पहले से है ✅",
        "hinglish": "{name} pehle se hai ✅",
    },
    # [221]: twin projects tidied on WhatsApp (archived through update_project, never deleted).
    "api.project_twins_found": {
        "english": "{name} already exists ✅ You have {count} projects with this name:",
        "manglish": "{name} ippo thanne undu ✅ Ee peril {count} project undu:",
        "malayalam": "{name} ഇപ്പോൾ തന്നെ ഉണ്ട് ✅ ഈ പേരിൽ {count} പ്രോജക്റ്റുകൾ ഉണ്ട്:",
        "hindi": "{name} पहले से है ✅ इस नाम के {count} प्रोजेक्ट हैं:",
        "hinglish": "{name} pehle se hai ✅ Is naam ke {count} projects hain:",
    },
    # PRC-23: a delivery saved on WhatsApp that filled an open purchase order, or that may belong to one.
    "api.delivery_on_order": {
        "english": "📦 On {ref} ({vendor}): {received} of {quantity} {unit} came",
        "manglish": "📦 {ref} ({vendor}): {quantity}-il {received} {unit} vannu",
        "malayalam": "📦 {ref} ({vendor}): {quantity}-ൽ {received} {unit} വന്നു",
        "hindi": "📦 {ref} ({vendor}): {quantity} में से {received} {unit} आया",
        "hinglish": "📦 {ref} ({vendor}): {quantity} mein se {received} {unit} aaya",
    },
    "api.delivery_open_orders": {
        "english": "📦 Not put on an order: {orders} still to come here. Say which order it is to count it there.",
        "manglish": "📦 Order-il cherthilla: {orders} ivide varaanundu. Ethu order aanennu paranjaal athil koottaam.",
        "malayalam": "📦 ഓർഡറിൽ ചേർത്തില്ല: {orders} ഇവിടെ വരാനുണ്ട്. ഏത് ഓർഡർ ആണെന്ന് പറഞ്ഞാൽ അതിൽ കൂട്ടാം.",
        "hindi": "📦 किसी ऑर्डर में नहीं जोड़ा: {orders} यहाँ आना बाकी है. कौन सा ऑर्डर है बताएँ तो उसमें गिन लेंगे.",
        "hinglish": "📦 Kisi order mein nahi joda: {orders} yahan aana baaki hai. Kaunsa order hai batao to usme gin lenge.",
    },
    "api.twin_line": {
        "english": "{number}. {name} · {sites} sites · {records} records",
        "manglish": "{number}. {name} · {sites} site · {records} records",
        "malayalam": "{number}. {name} · {sites} സൈറ്റ് · {records} റെക്കോർഡ്",
        "hindi": "{number}. {name} · {sites} साइट · {records} रिकॉर्ड",
        "hinglish": "{number}. {name} · {sites} site · {records} records",
    },
    "api.twin_archive": {
        "english": "🗂️ Archive copy {number} of *{name}* (no records)",
        "manglish": "🗂️ *{name}* copy {number} archive cheyyuka (records illa)",
        "malayalam": "🗂️ *{name}* കോപ്പി {number} ആർക്കൈവ് ചെയ്യുക (റെക്കോർഡ് ഇല്ല)",
        "hindi": "🗂️ *{name}* की कॉपी {number} आर्काइव करें (कोई रिकॉर्ड नहीं)",
        "hinglish": "🗂️ *{name}* ki copy {number} archive karein (koi record nahi)",
    },
    "api.project_twins_archive": {
        "english": "Number {number} stays. Save archives the empty copies: nothing is deleted.",
        "manglish": "{number}-aam number nilkkum. Save amarthiyaal records illaatha copies archive aakum: onnum delete aakilla.",
        "malayalam": "{number}-ാം നമ്പർ നിലനിൽക്കും. Save അമർത്തിയാൽ റെക്കോർഡ് ഇല്ലാത്ത കോപ്പികൾ ആർക്കൈവ് ആകും: ഒന്നും ഡിലീറ്റ് ആകില്ല.",
        "hindi": "नंबर {number} रहेगा. Save दबाने पर खाली कॉपियाँ आर्काइव होंगी: कुछ भी डिलीट नहीं होगा.",
        "hinglish": "Number {number} rahega. Save dabane par khaali copies archive hongi: kuch delete nahi hoga.",
    },
    "api.project_twins_pick": {
        "english": "More than one has records. Tell me which number to keep, and I'll get the others ready to archive (nothing is deleted).",
        "manglish": "Onniladhikam project-il records undu. Ethu number vekkanam ennu parayoo, baakki archive cheyyaan ready aakkaam (onnum delete aakilla).",
        "malayalam": "ഒന്നിലധികം പ്രോജക്റ്റുകളിൽ റെക്കോർഡ് ഉണ്ട്. ഏത് നമ്പർ വെക്കണം എന്ന് പറയൂ, ബാക്കി ആർക്കൈവ് ചെയ്യാൻ തയ്യാറാക്കാം (ഒന്നും ഡിലീറ്റ് ആകില്ല).",
        "hindi": "एक से ज़्यादा में रिकॉर्ड हैं. बताइए कौन सा नंबर रखना है, बाकी को आर्काइव के लिए तैयार कर दूँगा (कुछ डिलीट नहीं होगा).",
        "hinglish": "Ek se zyada mein records hain. Batao kaunsa number rakhna hai, baaki ko archive ke liye ready kar dunga (kuch delete nahi hoga).",
    },
    "api.project_twins": {
        "english": "({count} of them: please tidy them up on the dashboard)",
        "manglish": "({count} ennam undu: dashboard-il onnaakkoo)",
        "malayalam": "({count} എണ്ണം ഉണ്ട്: ഡാഷ്ബോർഡിൽ ഒന്നാക്കൂ)",
        "hindi": "({count} हैं: कृपया डैशबोर्ड पर ठीक कर लें)",
        "hinglish": "({count} hain: please dashboard par theek kar lein)",
    },
    "api.feedback_noted": {
        "english": "Thanks 🙏 I've passed it to the team. You'll see how it will look, and I'll tell you here when it's fixed.",
        "manglish": "Thanks 🙏 Team-nu koduthu. Ethu pole aakum ennu kaanikkaam, sheriyaakumbol ivide ariyikkaam.",
        "malayalam": "നന്ദി 🙏 ടീമിന് കൊടുത്തു. എങ്ങനെ ആകുമെന്ന് കാണിക്കാം, ശരിയാകുമ്പോൾ ഇവിടെ അറിയിക്കാം.",
        "hindi": "धन्यवाद 🙏 मैंने टीम को बता दिया है। आपको दिखा देंगे कि यह कैसा दिखेगा, और ठीक होने पर यहीं बताएँगे।",
        "hinglish": "Thanks 🙏 Maine team ko bata diya. Aapko dikha denge ki ye kaisa dikhega, aur theek hone par yahin batayenge.",
    },
    "api.feedback_got_why": {
        "english": "Thanks 👍 Added to your request. You'll see how it will look before it changes.",
        "manglish": "Thanks 👍 Ningalude request-il cherthu. Maattunnathinu munpu ethu pole aakum ennu kaanikkaam.",
        "malayalam": "നന്ദി 👍 നിങ്ങളുടെ അഭ്യർത്ഥനയിൽ ചേർത്തു. മാറ്റുന്നതിനു മുൻപ് എങ്ങനെ ആകുമെന്ന് കാണിക്കാം.",
        "hindi": "धन्यवाद 👍 आपकी रिक्वेस्ट में जोड़ दिया। बदलने से पहले आपको दिखा देंगे कि यह कैसा दिखेगा।",
        "hinglish": "Thanks 👍 Aapki request mein jod diya. Badalne se pehle aapko dikha denge ki ye kaisa dikhega.",
    },
    "api.thanks": {
        "english": "Thanks 👍",
        "manglish": "Thanks 👍",
        "malayalam": "നന്ദി 👍",
        "hindi": "धन्यवाद 👍",
        "hinglish": "Thanks 👍",
    },
    # WA-210: the preview card's Remove, and the short "Saved" after a list shown on the card.
    "api.removed": {
        "english": "Removed *{item}*.",
        "manglish": "*{item}* maatti.",
        "malayalam": "*{item}* നീക്കി.",
        "hindi": "*{item}* हटा दिया।",
        "hinglish": "*{item}* hata diya.",
    },
    "api.removed_all": {
        "english": "Removed *{item}*. Nothing is waiting to save now.",
        "manglish": "*{item}* maatti. Ini save cheyyaan onnum illa.",
        "malayalam": "*{item}* നീക്കി. ഇനി സേവ് ചെയ്യാൻ ഒന്നുമില്ല.",
        "hindi": "*{item}* हटा दिया। अब सेव करने को कुछ नहीं है।",
        "hinglish": "*{item}* hata diya. Ab save karne ko kuch nahi hai.",
    },
    "api.saved_short": {
        "english": "✅ Saved.",
        "manglish": "✅ Save aayi.",
        "malayalam": "✅ സേവ് ആയി.",
        "hindi": "✅ सेव हो गया।",
        "hinglish": "✅ Save ho gaya.",
    },
    # [267]: a button tapped on a card that was already saved.
    "api.already_saved": {
        "english": "✅ Already saved.",
        "manglish": "✅ Ithu munpe save aayittund.",
        "malayalam": "✅ ഇത് നേരത്തെ സേവ് ആയിട്ടുണ്ട്.",
        "hindi": "✅ यह पहले ही सेव हो चुका है।",
        "hinglish": "✅ Yeh pehle hi save ho chuka hai.",
    },
    # [221]: an answer that comes after an AI pause says which message it answers.
    "api.late_answer": {
        "english": "⏱️ Your {kind} from {time}:",
        "manglish": "⏱️ {time}-nu ayacha {kind}:",
        "malayalam": "⏱️ {time}-ന് അയച്ച {kind}:",
        "hindi": "⏱️ {time} बजे का आपका {kind}:",
        "hinglish": "⏱️ {time} baje ka aapka {kind}:",
    },
    # [264]: a card that holds only a report send: its line, the Send sentence, and what the tap did.
    "api.send_line": {
        "english": "📤 Today's report for *{project}*",
        "manglish": "📤 *{project}* innathe report",
        "malayalam": "📤 *{project}* ഇന്നത്തെ റിപ്പോർട്ട്",
        "hindi": "📤 *{project}* की आज की रिपोर्ट",
        "hinglish": "📤 *{project}* ki aaj ki report",
    },
    "api.press_send": {
        "english": "Tap *Send* and it goes out in about a minute.",
        "manglish": "*Send* amarthiyaal oru minute-il report pokum.",
        "malayalam": "*Send* അമർത്തിയാൽ ഒരു മിനിറ്റിൽ റിപ്പോർട്ട് പോകും.",
        "hindi": "*Send* दबाइए, लगभग एक मिनट में रिपोर्ट चली जाएगी।",
        "hinglish": "*Send* dabaiye, ek minute mein report chali jayegi.",
    },
    "api.report_sent": {
        "english": "📤 Report sent: {line}. It reaches the people who get the daily report in about a minute.",
        "manglish": "📤 Report ayachu: {line}. Daily report kittunna ellaavarkkum oru minute-il ethum.",
        "malayalam": "📤 റിപ്പോർട്ട് അയച്ചു: {line}. ദിവസ റിപ്പോർട്ട് കിട്ടുന്ന എല്ലാവർക്കും ഒരു മിനിറ്റിൽ എത്തും.",
        "hindi": "📤 रिपोर्ट भेज दी: {line}. लगभग एक मिनट में रोज़ की रिपोर्ट पाने वाले सबको पहुँच जाएगी।",
        "hinglish": "📤 Report bhej di: {line}. Ek minute mein daily report paane wale sabko pahunch jayegi.",
    },
    "api.press_save": {
        "english": "Tap *Save* to record these.",
        "manglish": "Ithokke record cheyyaan *Save* amarthuka.",
        "malayalam": "ഇവ രേഖപ്പെടുത്താൻ *Save* അമർത്തുക.",
        "hindi": "इन्हें दर्ज करने के लिए *Save* दबाइए।",
        "hinglish": "Inhe record karne ke liye *Save* dabaiye.",
    },
    "api.still_waiting": {
        "english": "⏳ {count} still waiting to save (the list above). Tap *Save* to record.",
        "manglish": "⏳ {count} ennam save cheyyaan baakki und (mukalile list). Record cheyyaan *Save* amarthuka.",
        "malayalam": "⏳ {count} എണ്ണം സേവ് ചെയ്യാൻ ബാക്കിയുണ്ട് (മുകളിലെ ലിസ്റ്റ്). രേഖപ്പെടുത്താൻ *Save* അമർത്തുക.",
        "hindi": "⏳ {count} सेव होना बाकी है (ऊपर की सूची)। दर्ज करने के लिए *Save* दबाइए।",
        "hinglish": "⏳ {count} save hona baaki hai (upar ki list). Record karne ke liye *Save* dabaiye.",
    },
    "api.boq_on": {
        "english": "📐 On the BOQ: {lines}",
        "manglish": "📐 BOQ-il cherthu: {lines}",
        "malayalam": "📐 BOQ-യിൽ ചേർത്തു: {lines}",
        "hindi": "📐 BOQ में जोड़ा: {lines}",
        "hinglish": "📐 BOQ mein joda: {lines}",
    },
    "api.boq_which": {
        "english": "📐 Which BOQ line is *{work}* on? Choose it below; if none fits, the office puts it on a line.",
        "manglish": "📐 *{work}* ethu BOQ line-il aanu? Thaazhe ninnu thiranjedukkuka; onnum sheri allenkil office cherkkum.",
        "malayalam": "📐 *{work}* ഏത് BOQ ലൈനിൽ ആണ്? താഴെ നിന്ന് തിരഞ്ഞെടുക്കുക; ഒന്നും ശരിയല്ലെങ്കിൽ ഓഫീസ് ചേർക്കും.",
        "hindi": "📐 *{work}* किस BOQ लाइन पर है? नीचे से चुनिए; कोई सही न हो तो ऑफिस जोड़ देगा।",
        "hinglish": "📐 *{work}* kis BOQ line par hai? Neeche se chuniye; koi sahi na ho to office jod dega.",
    },
    "api.boq_over": {
        "english": "📐 *{work}* would take *{line}* to {after} of {planned} {unit}, more than planned, so it is not on a line yet. Which BOQ line is it? Choose it below, or the office checks it.",
        "manglish": "📐 *{work}* *{line}*-il cherthaal {planned} {unit}-il {after} aakum, plan-ne kaalum kooduthal, athukondu ippo oru line-ilum cherthilla. Ethu BOQ line aanu? Thaazhe ninnu thiranjedukkuka, allenkil office nokkum.",
        "malayalam": "📐 *{work}* *{line}*-ൽ ചേർത്താൽ {planned} {unit}-ൽ {after} ആകും, പ്ലാനിനേക്കാൾ കൂടുതൽ, അതുകൊണ്ട് ഇപ്പോൾ ഒരു ലൈനിലും ചേർത്തില്ല. ഏത് BOQ ലൈൻ ആണ്? താഴെ നിന്ന് തിരഞ്ഞെടുക്കുക, അല്ലെങ്കിൽ ഓഫീസ് നോക്കും.",
        "hindi": "📐 *{work}* से *{line}* {planned} {unit} में {after} हो जाएगा, प्लान से ज़्यादा, इसलिए अभी किसी लाइन पर नहीं जोड़ा। कौन सी BOQ लाइन है? नीचे से चुनिए, या ऑफिस देखेगा।",
        "hinglish": "📐 *{work}* se *{line}* {planned} {unit} mein {after} ho jayega, plan se zyada, isliye abhi kisi line par nahi joda. Kaun si BOQ line hai? Neeche se chuniye, ya office dekhega.",
    },
    "api.boq_change": {
        "english": "Wrong line? Change it below.",
        "manglish": "Line thettiyo? Thaazhe ninnu maattuka.",
        "malayalam": "ലൈൻ തെറ്റിയോ? താഴെ നിന്ന് മാറ്റുക.",
        "hindi": "लाइन गलत है? नीचे से बदलिए।",
        "hinglish": "Line galat hai? Neeche se badaliye.",
    },
    "api.boq_off": {
        "english": "✅ Taken off the BOQ: the office puts it on the right line.",
        "manglish": "✅ BOQ-il ninnu maatti: office sheriyaaya line-il cherkkum.",
        "malayalam": "✅ BOQ-ൽ നിന്ന് മാറ്റി: ഓഫീസ് ശരിയായ ലൈനിൽ ചേർക്കും.",
        "hindi": "✅ BOQ से हटा दिया: ऑफिस सही लाइन पर जोड़ेगा।",
        "hinglish": "✅ BOQ se hata diya: office sahi line par jodega.",
    },
    "api.boq_more": {
        "english": "{n} more after this",
        "manglish": "ithu kazhinju {n} koodi",
        "malayalam": "ഇത് കഴിഞ്ഞ് {n} കൂടി",
        "hindi": "इसके बाद {n} और",
        "hinglish": "iske baad {n} aur",
    },
    "api.boq_skipped": {
        "english": "OK, the office puts that one on a line.",
        "manglish": "Sheri, athu office line-il cherkkum.",
        "malayalam": "ശരി, അത് ഓഫീസ് ലൈനിൽ ചേർക്കും.",
        "hindi": "ठीक है, उसे ऑफिस लाइन पर जोड़ देगा।",
        "hinglish": "Theek hai, use office line par jod dega.",
    },
    "api.boq_put": {
        "english": "✅ Put on the BOQ line *{work}*.",
        "manglish": "✅ BOQ line *{work}*-il cherthu.",
        "malayalam": "✅ BOQ ലൈൻ *{work}*-ൽ ചേർത്തു.",
        "hindi": "✅ BOQ लाइन *{work}* पर जोड़ा।",
        "hinglish": "✅ BOQ line *{work}* par joda.",
    },
    "api.extra_ask": {
        "english": "If it is extra, tap *Save* and it is recorded anyway; if not, tap *Cancel*.",
        "manglish": "Ithu extra aanenkil *Save* amarthuka, record aakum; allenkil *Cancel* amarthuka.",
        "malayalam": "ഇത് എക്സ്ട്രാ ആണെങ്കിൽ *Save* അമർത്തുക, രേഖപ്പെടുത്തും; അല്ലെങ്കിൽ *Cancel* അമർത്തുക.",
        "hindi": "अगर यह अतिरिक्त है तो *Save* दबाइए, दर्ज हो जाएगा; नहीं तो *Cancel* दबाइए।",
        "hinglish": "Agar yeh extra hai to *Save* dabaiye, record ho jayega; nahi to *Cancel* dabaiye.",
    },
    "api.nothing_on_card": {
        "english": "Nothing from that card is waiting any more: it was saved, cancelled or held already. Send what you need and I'll get it ready.",
        "manglish": "Aa card-il ullathonnum ippo save cheyyaan baakki illa: athu save aayo, cancel aayo, maatti vecho kazhinju. Vendathu ayachaal njan ready aakkaam.",
        "malayalam": "ആ കാർഡിലുള്ളതൊന്നും ഇപ്പോൾ സേവ് ചെയ്യാൻ ബാക്കിയില്ല: അത് സേവ് ആയോ, ക്യാൻസൽ ആയോ, മാറ്റി വെച്ചോ കഴിഞ്ഞു. വേണ്ടത് അയച്ചാൽ ഞാൻ തയ്യാറാക്കാം.",
        "hindi": "उस कार्ड में अब कुछ बाकी नहीं है: वह सेव, कैंसल या रोका जा चुका है। जो चाहिए भेजिए, मैं तैयार कर दूँगा।",
        "hinglish": "Us card mein ab kuch baaki nahi hai: woh save, cancel ya hold ho chuka hai. Jo chahiye bhejiye, main ready kar dunga.",
    },
    "api.question_closed": {
        "english": "That question is closed now, so I haven't used that answer.",
        "manglish": "Aa chodyam ippo close aayi, athukondu aa utharam njan eduthittilla.",
        "malayalam": "ആ ചോദ്യം ഇപ്പോൾ ക്ലോസ് ആയി, അതുകൊണ്ട് ആ ഉത്തരം ഞാൻ എടുത്തിട്ടില്ല.",
        "hindi": "वह सवाल अब बंद हो चुका है, इसलिए मैंने वह जवाब नहीं लिया।",
        "hinglish": "Woh sawaal ab band ho chuka hai, isliye maine woh jawaab nahi liya.",
    },
    "api.cancelled": {
        "english": "Cancelled. Nothing was saved.",
        "manglish": "Cancel cheythu. Onnum save aayilla.",
        "malayalam": "ക്യാൻസൽ ചെയ്തു. ഒന്നും സേവ് ആയില്ല.",
        "hindi": "कैंसल कर दिया। कुछ भी सेव नहीं हुआ।",
        "hinglish": "Cancel kar diya. Kuch bhi save nahi hua.",
    },
    "api.report_gone": {
        "english": "Today's report has already gone out, and nothing new has been saved since. Send me what's new and I can send it again.",
        "manglish": "Innathe report already ayachu kazhinju, athinu shesham puthiyathu onnum save cheythittilla. Puthiyathu undenkil parayu, njan veendum ayakkam.",
        "malayalam": "ഇന്നത്തെ റിപ്പോർട്ട് നേരത്തെ അയച്ചു കഴിഞ്ഞു, അതിനു ശേഷം പുതിയതൊന്നും സേവ് ചെയ്തിട്ടില്ല. പുതിയത് ഉണ്ടെങ്കിൽ പറയൂ, ഞാൻ വീണ്ടും അയയ്ക്കാം.",
        "hindi": "आज की रिपोर्ट पहले ही भेजी जा चुकी है, और उसके बाद कुछ नया सेव नहीं हुआ है। नया कुछ हो तो बताइए, मैं फिर से भेज दूँगा।",
        "hinglish": "Aaj ki report pehle hi bheji ja chuki hai, aur uske baad kuch naya save nahi hua. Naya kuch ho to bataiye, main phir se bhej dunga.",
    },
    "api.which_site": {
        "english": "Which site is this for?",
        "manglish": "Ithu ethu site-il aanu?",
        "malayalam": "ഇത് ഏത് സൈറ്റിലാണ്?",
        "hindi": "यह किस साइट के लिए है?",
        "hinglish": "Yeh kis site ke liye hai?",
    },
    # WA-280: the code's own question for a line it holds (the buttons under it are the choices).
    "api.which_material": {
        "english": "Which {word} is it?",
        "manglish": "Ethu {word} aanu?",
        "malayalam": "ഏത് {word} ആണ്?",
        "hindi": "कौन सा {word} है?",
        "hinglish": "Kaun sa {word} hai?",
    },
    "api.which_one": {
        "english": "Which one is it?",
        "manglish": "Ethu aanu?",
        "malayalam": "ഏതാണ്?",
        "hindi": "कौन सा है?",
        "hinglish": "Kaun sa hai?",
    },
    "api.which_unit": {
        "english": "In which unit?",
        "manglish": "Ethu unit-il aanu?",
        "malayalam": "ഏത് യൂണിറ്റിലാണ്?",
        "hindi": "किस यूनिट में?",
        "hinglish": "Kis unit mein?",
    },
    # WA-284: a material said with no quantity ("steel um vannu"): the code asks, never a number made up.
    "api.how_much": {
        "english": "How much {word}? (with the unit, like 2 ton or 50 bags)",
        "manglish": "{word} ethra? (unit koode parayu, eg 2 ton, 50 bags)",
        "malayalam": "{word} എത്ര? (യൂണിറ്റ് കൂടി പറയൂ, ഉദാ: 2 ടൺ, 50 ബാഗ്)",
        "hindi": "{word} कितना? (यूनिट के साथ बताएं, जैसे 2 टन, 50 बैग)",
        "hinglish": "{word} kitna? (unit ke saath batayein, jaise 2 ton, 50 bags)",
    },
    "api.which_person": {
        "english": "Which person is it?",
        "manglish": "Ethu aalaanu?",
        "malayalam": "ഏത് ആളാണ്?",
        "hindi": "कौन सा व्यक्ति है?",
        "hinglish": "Kaun sa person hai?",
    },
    "api.nothing_to_cancel": {
        "english": "There is nothing waiting to cancel.",
        "manglish": "Cancel cheyyaan onnum baakki illa.",
        "malayalam": "ക്യാൻസൽ ചെയ്യാൻ ഒന്നും ബാക്കിയില്ല.",
        "hindi": "कैंसल करने के लिए कुछ बाकी नहीं है।",
        "hinglish": "Cancel karne ke liye kuch baaki nahi hai.",
    },
    "api.refused_dropped": {
        "english": "The ❌ lines are not saved yet. Just tell me what to change (only the missing part) and I'll put them back on the list.",
        "manglish": "❌ ulla lines ithuvare save aayittilla. Enthaanu maattendathu ennu maathram paranjaal mathi, njan veendum list-il idaam.",
        "malayalam": "❌ ഉള്ള വരികൾ ഇതുവരെ സേവ് ആയിട്ടില്ല. എന്താണ് മാറ്റേണ്ടത് എന്ന് മാത്രം പറഞ്ഞാൽ മതി, ഞാൻ വീണ്ടും ലിസ്റ്റിൽ ഇടാം.",
        "hindi": "❌ वाली पंक्तियाँ अभी सेव नहीं हुईं। बस बताइए क्या बदलना है (सिर्फ़ जो छूटा है), मैं उन्हें फिर से सूची में डाल दूँगा।",
        "hinglish": "❌ wali lines abhi save nahi hui. Bas bataiye kya badalna hai (sirf jo chhoota hai), main unhe phir list mein daal dunga.",
    },
    "api.not_held": {
        "english": "⚠️ Not on the list, nothing saved for: {lines}. Please send these again.",
        "manglish": "⚠️ Ithu list-il illa, save aayittilla: {lines}. Ithu onnu koodi ayakkoo.",
        "malayalam": "⚠️ ഇവ ലിസ്റ്റിൽ ഇല്ല, സേവ് ആയിട്ടില്ല: {lines}. ഇവ ഒന്നുകൂടി അയക്കൂ.",
        "hindi": "⚠️ ये सूची में नहीं हैं, सेव नहीं हुए: {lines}. इन्हें फिर से भेजिए।",
        "hinglish": "⚠️ Ye list mein nahi hain, save nahi hue: {lines}. Inhe phir se bhejiye.",
    },
    "api.nothing_held": {
        "english": "I haven't got anything ready to save yet. Please send it again, with what's missing.",
        "manglish": "Save cheyyaan ippo onnum ready aayittilla. Illaathathu koode cherthu onnu koodi ayakkoo.",
        "malayalam": "സേവ് ചെയ്യാൻ ഇതുവരെ ഒന്നും തയ്യാറായിട്ടില്ല. വിട്ടുപോയ കാര്യം കൂടി ചേർത്ത് ഒന്നുകൂടി അയക്കൂ.",
        "hindi": "सेव करने के लिए अभी कुछ तैयार नहीं है। जो छूटा है उसके साथ फिर भेजिए।",
        "hinglish": "Save karne ke liye abhi kuch ready nahi hai. Jo chhoota hai uske saath phir bhejiye.",
    },
    # Live, 15 Nov (Aprodac): the same steel sent again after it was saved got "nothing is ready, send it again".
    "api.repeat_of_saved": {
        "english": "Already saved in this chat: {lines}. Nothing new was added. If this is another one (a new "
                   "delivery), say so and I'll add it.",
        "manglish": "Ithu ee chat-il nerathe save aayittundu: {lines}. Onnum puthiyathaayi cherthittilla. Ithu "
                    "puthiya onnaanenkil (puthiya delivery), athu paranjal njan cherkkaam.",
        "malayalam": "ഇത് ഈ ചാറ്റിൽ നേരത്തെ സേവ് ആയിട്ടുണ്ട്: {lines}. പുതിയതായി ഒന്നും ചേർത്തിട്ടില്ല. ഇത് പുതിയ ഒന്നാണെങ്കിൽ "
                     "(പുതിയ ഡെലിവറി), അത് പറഞ്ഞാൽ ഞാൻ ചേർക്കാം.",
        "hindi": "यह इस चैट में पहले ही सेव हो चुका है: {lines}. कुछ नया नहीं जोड़ा गया। अगर यह नया है (नई डिलीवरी), तो बताइए, "
                 "मैं जोड़ दूँगा।",
        "hinglish": "Yeh is chat mein pehle hi save ho chuka hai: {lines}. Kuch naya nahi joda. Agar yeh naya hai (nayi "
                    "delivery), bataiye, main jod dunga.",
    },
    "preview.ask": {
        "english": "👀 *Preview* of the change you asked for. Is this how you want it? We're already building it.",
        "manglish": "👀 Ningal chodicha maattathinte *preview*. Ingane aano venda? Njangal ithu undaakki thudangi.",
        "malayalam": "👀 നിങ്ങൾ ചോദിച്ച മാറ്റത്തിന്റെ *പ്രിവ്യൂ*. ഇങ്ങനെയാണോ വേണ്ടത്? ഞങ്ങൾ ഇത് ഉണ്ടാക്കി തുടങ്ങി.",
        "hindi": "👀 आपने जो बदलाव माँगा, उसका *प्रीव्यू*। क्या आपको ऐसा ही चाहिए? हम इसे बना रहे हैं।",
        "hinglish": "👀 Aapne jo badlav maanga, uska *preview*. Kya aapko aisa hi chahiye? Hum ise bana rahe hain.",
    },
    "preview.confirm": {
        "english": "Confirm ✅", "manglish": "Sheri ✅", "malayalam": "ശരി ✅", "hindi": "ठीक है ✅", "hinglish": "Theek hai ✅",
    },
    "preview.change": {
        "english": "Change it ✏️", "manglish": "Maattanam ✏️", "malayalam": "മാറ്റണം ✏️", "hindi": "बदलना है ✏️", "hinglish": "Badalna hai ✏️",
    },
    "preview.confirmed": {
        "english": "Thanks 👍 We'll finish it like that and message you here when it's live.",
        "manglish": "Thanks 👍 Ingane thanne theerkkaam, live aakumbol ivide ariyikkaam.",
        "malayalam": "നന്ദി 👍 ഇങ്ങനെ തന്നെ തീർക്കാം, ലൈവ് ആകുമ്പോൾ ഇവിടെ അറിയിക്കാം.",
        "hindi": "धन्यवाद 👍 हम इसे ऐसे ही पूरा करेंगे और लाइव होने पर यहीं बताएँगे।",
        "hinglish": "Thanks 👍 Hum ise aise hi poora karenge aur live hone par yahin batayenge.",
    },
    "preview.what_change": {
        "english": "Sure. What should be different? Send it as a message or a voice note and I'll pass it to the team building it.",
        "manglish": "Sheri. Enthaanu maattendathu? Message aayo voice note aayo ayakkoo, njan team-nu kodukkaam.",
        "malayalam": "ശരി. എന്താണ് മാറ്റേണ്ടത്? മെസ്സേജ് ആയോ വോയ്സ് നോട്ട് ആയോ അയക്കൂ, ഞാൻ ടീമിന് കൊടുക്കാം.",
        "hindi": "ठीक है। क्या अलग होना चाहिए? मैसेज या वॉइस नोट भेजिए, मैं टीम को दे दूँगा।",
        "hinglish": "Theek hai. Kya alag hona chahiye? Message ya voice note bhejiye, main team ko de dunga.",
    },
    "release.works": {
        "english": "Thank you 👍 Glad it works.",
        "manglish": "Thanks 👍 Work aakunnundallo, santhosham.",
        "malayalam": "നന്ദി 👍 ശരിയായി പ്രവർത്തിക്കുന്നതിൽ സന്തോഷം.",
        "hindi": "धन्यवाद 👍 अच्छा लगा कि यह चल रहा है।",
        "hinglish": "Thanks 👍 Accha laga ki ye chal raha hai.",
    },
    # TM-69 (3 Nov): never "what is still wrong?" -- the team reads what happened, finds it and tells them.
    "release.still_wrong": {
        "english": "Sorry 🙏 You're right. The team is looking at what went wrong now; I'll tell you here what we find.",
        "manglish": "Sorry 🙏 Sheriyaanu. Enthaanu thettiyathennu team ippo nokkunnu; kandupidichathu ivide parayaam.",
        "malayalam": "ക്ഷമിക്കണം 🙏 ശരിയാണ്. എന്താണ് തെറ്റിയതെന്ന് ടീം ഇപ്പോൾ നോക്കുന്നു; കണ്ടെത്തിയത് ഇവിടെ പറയാം.",
        "hindi": "माफ़ कीजिए 🙏 आप सही हैं। टीम अभी देख रही है कि क्या गलत हुआ; जो मिलेगा, यहीं बताऊँगा।",
        "hinglish": "Sorry 🙏 Aap sahi hain. Team abhi dekh rahi hai ki kya galat hua; jo milega, yahin bataunga.",
    },
    # TM-69: the team bot's progress messages to the person who asked (runtime/request_progress.py).
    "progress.fixing": {
        "english": "🛠 The team is fixing it now. I'll message you here when it works. {ref}",
        "manglish": "🛠 Team ithu ippo sheriyaakkunnu. Work aakumbol ivide message cheyyaam. {ref}",
        "malayalam": "🛠 ടീം ഇത് ഇപ്പോൾ ശരിയാക്കുന്നു. ശരിയാകുമ്പോൾ ഇവിടെ അറിയിക്കാം. {ref}",
        "hindi": "🛠 टीम अभी इसे ठीक कर रही है। ठीक होते ही यहीं बताऊँगा। {ref}",
        "hinglish": "🛠 Team abhi ise theek kar rahi hai. Theek hote hi yahin bataunga. {ref}",
    },
    "progress.again_head": {
        "english": "Update: the first fix wasn't fully right. Here's what we found:",
        "manglish": "Update: aadyathe fix muzhuvan sheriyaayilla. Njangal kandupidichathu:",
        "malayalam": "അപ്ഡേറ്റ്: ആദ്യത്തെ ഫിക്സ് പൂർണ്ണമായി ശരിയായില്ല. ഞങ്ങൾ കണ്ടെത്തിയത്:",
        "hindi": "अपडेट: पहला फ़िक्स पूरी तरह ठीक नहीं था। हमें यह मिला:",
        "hinglish": "Update: pehla fix poori tarah theek nahi tha. Humein ye mila:",
    },
    "progress.slow": {
        "english": "⏳ Still working on {ref}: it needs more work than a quick fix. I haven't forgotten; I'll tell you here when it's done.",
        "manglish": "⏳ {ref} ippozhum cheythukondirikkunnu: oru cheriya fix-ne kaal pani undu. Marannittilla; theerumbol ivide parayaam.",
        "malayalam": "⏳ {ref} ഇപ്പോഴും ചെയ്തുകൊണ്ടിരിക്കുന്നു: ഒരു ചെറിയ ഫിക്സിനേക്കാൾ പണിയുണ്ട്. മറന്നിട്ടില്ല; തീരുമ്പോൾ ഇവിടെ പറയാം.",
        "hindi": "⏳ {ref} पर अभी काम चल रहा है: यह छोटे फ़िक्स से ज़्यादा काम है। भूला नहीं हूँ; पूरा होते ही यहीं बताऊँगा।",
        "hinglish": "⏳ {ref} par abhi kaam chal raha hai: ye chhote fix se zyada kaam hai. Bhoola nahi hoon; poora hote hi yahin bataunga.",
    },
    "outage.budget": {
        "english": "Got it 👍 Mesiri's AI is paused for a short while (the team has been told). Your message is kept and I'll do it as soon as it's back.",
        "manglish": "Sheri 👍 Mesiri-yude AI kurachu neram nirthi vechirikkunnu (team-ne ariyichu). Message sookshichittundu, thirichu vannal udane cheyyaam.",
        "malayalam": "ശരി 👍 Mesiri-യുടെ AI കുറച്ചു നേരം നിർത്തിയിരിക്കുന്നു (ടീമിനെ അറിയിച്ചു). സന്ദേശം സൂക്ഷിച്ചിട്ടുണ്ട്, തിരിച്ചു വന്നാൽ ഉടനെ ചെയ്യാം.",
        "hindi": "ठीक है 👍 Mesiri का AI थोड़ी देर के लिए रुका है (टीम को बता दिया है)। आपका संदेश रखा है, वापस आते ही कर दूँगा।",
        "hinglish": "Theek hai 👍 Mesiri ka AI thodi der ke liye ruka hai (team ko bata diya hai). Aapka message rakha hai, wapas aate hi kar dunga.",
    },
    "outage.queued": {
        "english": "Got it 👍 I'll process this in a few minutes.",
        "manglish": "Sheri 👍 njan ithu kurachu minutil cheyyaam.",
        "malayalam": "ശരി 👍 ഞാൻ ഇത് കുറച്ച് മിനിറ്റിനുള്ളിൽ ചെയ്യാം.",
        "hindi": "ठीक है 👍 मैं इसे कुछ मिनट में कर दूँगा.",
        "hinglish": "Theek hai 👍 main ise kuch minute mein kar dunga.",
    },
    "outage.gave_up": {
        "english": "Sorry, I couldn't process that message — nothing was saved. Please send it again in a little while.",
        "manglish": "Kshamikkanam, aa message process cheyyaan pattiyilla — onnum save cheythilla. Kurachu kazhinju onnu koodi ayakkamo.",
        "malayalam": "ക്ഷമിക്കണം, ആ സന്ദേശം പ്രോസസ് ചെയ്യാൻ കഴിഞ്ഞില്ല — ഒന്നും സേവ് ചെയ്തില്ല. കുറച്ചു കഴിഞ്ഞ് ഒന്നുകൂടി അയയ്ക്കാമോ.",
        "hindi": "माफ़ कीजिए, वह संदेश प्रोसेस नहीं हो सका — कुछ सेव नहीं हुआ. थोड़ी देर बाद फिर भेजिए.",
        "hinglish": "Sorry, woh message process nahi ho saka — kuch save nahi hua. Thodi der baad phir bhejo.",
    },
    "outage.kept": {
        "english": "Sorry, I couldn't do that message yet — nothing was saved. I've kept it: I'll do it as soon as you send your next message.",
        "manglish": "Kshamikkanam, aa message ippo cheyyaan pattiyilla — onnum save aayilla. Njan athu sookshichittundu: adutha message ayakkumbol aadyam athu cheyyaam.",
        "malayalam": "ക്ഷമിക്കണം, ആ സന്ദേശം ഇപ്പോൾ ചെയ്യാൻ കഴിഞ്ഞില്ല — ഒന്നും സേവ് ആയില്ല. ഞാൻ അത് സൂക്ഷിച്ചിട്ടുണ്ട്: അടുത്ത സന്ദേശം അയയ്ക്കുമ്പോൾ ആദ്യം അത് ചെയ്യാം.",
        "hindi": "माफ़ कीजिए, वह संदेश अभी नहीं हो सका — कुछ सेव नहीं हुआ. मैंने उसे रख लिया है: आपके अगले संदेश पर पहले वही करूँगा.",
        "hinglish": "Sorry, woh message abhi nahi ho saka — kuch save nahi hua. Maine use rakh liya hai: aapke agle message par pehle wahi karunga.",
    },
    "outage.resend": {
        "english": "I can't process messages right now — nothing was saved. Please send it again in a few minutes.",
        "manglish": "Ippo message process cheyyaan pattunnilla — onnum save cheythilla. Kurachu minuttu kazhinju onnu koodi ayakkamo.",
        "malayalam": "ഇപ്പോൾ സന്ദേശങ്ങൾ പ്രോസസ് ചെയ്യാൻ കഴിയുന്നില്ല — ഒന്നും സേവ് ചെയ്തില്ല. കുറച്ച് മിനിറ്റ് കഴിഞ്ഞ് ഒന്നുകൂടി അയയ്ക്കാമോ.",
        "hindi": "अभी संदेश प्रोसेस नहीं हो पा रहे — कुछ सेव नहीं हुआ. कुछ मिनट बाद फिर भेजिए.",
        "hinglish": "Abhi messages process nahi ho pa rahe — kuch save nahi hua. Kuch minute baad phir bhejo.",
    },
    "outage.not_now": {
        "english": "I couldn't work on that just now. Please send it again in a minute.",
        "manglish": "Ippo athu cheyyaan pattiyilla. Oru minute kazhinju onnu koodi ayakkamo.",
        "malayalam": "ഇപ്പോൾ അത് ചെയ്യാൻ കഴിഞ്ഞില്ല. ഒരു മിനിറ്റ് കഴിഞ്ഞ് ഒന്നുകൂടി അയയ്ക്കാമോ.",
        "hindi": "अभी इस पर काम नहीं हो सका. एक मिनट बाद फिर भेजिए.",
        "hinglish": "Abhi ispe kaam nahi ho saka. Ek minute baad phir bhejo.",
    },
    "api.photo_added": {
        "english": "📷 Got it: {count} photos now.",
        "manglish": "📷 Kitti: ippo {count} photos aayi.",
        "malayalam": "📷 കിട്ടി: ഇപ്പോൾ {count} ഫോട്ടോ ആയി.",
        "hindi": "📷 मिल गई: अब {count} फोटो हैं.",
        "hinglish": "📷 Mil gayi: ab {count} photos hain.",
    },
    "api.photo_which": {
        "english": "📷 Which work is this photo of?",
        "manglish": "📷 Ee photo ethu work-inte aanu?",
        "malayalam": "📷 ഈ ഫോട്ടോ ഏത് പണിയുടേതാണ്?",
        "hindi": "📷 यह फोटो किस काम की है?",
        "hinglish": "📷 Yeh photo kis kaam ki hai?",
    },
    "photo.cant_read": {
        "english": "I couldn't read that photo. Please send it again, or type what it is.",
        "manglish": "Aa photo vaayikkaan pattiyilla. Onnu koodi ayakkamo, allenkil enthaanennu type cheyyamo.",
        "malayalam": "ആ ഫോട്ടോ വായിക്കാൻ കഴിഞ്ഞില്ല. ഒന്നുകൂടി അയയ്ക്കാമോ, അല്ലെങ്കിൽ എന്താണെന്ന് ടൈപ്പ് ചെയ്യാമോ.",
        "hindi": "वह फोटो पढ़ी नहीं जा सकी. फिर भेजिए, या लिखकर बताइए कि वह क्या है.",
        "hinglish": "Woh photo padhi nahi ja saki. Phir bhejo, ya type karke batao woh kya hai.",
    },
    "card.still_open": {
        "english": "Still to save:",
        "manglish": "Ippozhum save aakaanullathu:",
        "malayalam": "ഇനിയും സേവ് ചെയ്യാനുള്ളത്:",
        "hindi": "अभी सेव होना बाकी है:",
        "hinglish": "Abhi save hona baaki hai:",
    },
    "card.answer_failed": {
        "english": "I couldn't apply that answer.",
        "manglish": "Aa utharam edukkan pattiyilla.",
        "malayalam": "ആ ഉത്തരം എടുക്കാൻ കഴിഞ്ഞില്ല.",
        "hindi": "वह जवाब लागू नहीं हो सका.",
        "hinglish": "Woh jawab lagu nahi ho saka.",
    },
    "project.created": {
        "english": "Project {name} created ✅{size}. Send its updates now, or tell me what's next.",
        "manglish": "Project {name} undaakki ✅{size}. Ini ithinte updates ayakkaam, allenkil adutha karyam parayoo.",
        "malayalam": "പ്രോജക്റ്റ് {name} ഉണ്ടാക്കി ✅{size}. ഇനി ഇതിന്റെ അപ്ഡേറ്റുകൾ അയയ്ക്കാം, അല്ലെങ്കിൽ അടുത്തത് പറയൂ.",
        "hindi": "प्रोजेक्ट {name} बन गया ✅{size}. अब इसके अपडेट भेजिए, या बताइए आगे क्या करना है.",
        "hinglish": "Project {name} ban gaya ✅{size}. Ab iske updates bhejo, ya batao aage kya karna hai.",
    },
    "site.created": {
        "english": "Site {name} created under {project} ✅. Send its updates now, or tell me what's next.",
        "manglish": "{project}-il site {name} undaakki ✅. Ini ithinte updates ayakkaam, allenkil adutha karyam parayoo.",
        "malayalam": "{project}-ൽ സൈറ്റ് {name} ഉണ്ടാക്കി ✅. ഇനി ഇതിന്റെ അപ്ഡേറ്റുകൾ അയയ്ക്കാം, അല്ലെങ്കിൽ അടുത്തത് പറയൂ.",
        "hindi": "{project} में साइट {name} बन गई ✅. अब इसके अपडेट भेजिए, या बताइए आगे क्या करना है.",
        "hinglish": "{project} mein site {name} ban gayi ✅. Ab iske updates bhejo, ya batao aage kya karna hai.",
    },
    "material.direction_cancelled": {
        "english": "Okay, nothing saved.",
        "manglish": "Sheri, onnum save cheythilla.",
        "malayalam": "ശരി, ഒന്നും സേവ് ചെയ്തില്ല.",
        "hindi": "ठीक है, कुछ सेव नहीं हुआ.",
        "hinglish": "Theek hai, kuch save nahi hua.",
    },
    # -- daily setup questions (SS-14), the start question (SS-34) and the first week's tips (SS-38), in the
    # owner's own language (SS-63, 16 Nov 2026). Malayalam and Hindi are machine-written: to be read by a native speaker.
    "setup.ask_branding": {
        "english": "Want your company name, logo and GSTIN on your daily report? Send a photo of your *letterhead or visiting card*, and your *logo* if you have one. Our team will set it up for you.",
        "manglish": "Daily report-il ningalude company name, logo, GSTIN venamo? *Letterhead allenkil visiting card*-inte oru photo ayakku, *logo* undenkil athum. Njangalude team set cheythu tharum.",
        "malayalam": "ദിവസ റിപ്പോർട്ടിൽ നിങ്ങളുടെ കമ്പനിയുടെ പേര്, ലോഗോ, GSTIN വേണോ? *ലെറ്റർഹെഡിന്റെയോ വിസിറ്റിംഗ് കാർഡിന്റെയോ* ഒരു ഫോട്ടോ അയക്കൂ, *ലോഗോ* ഉണ്ടെങ്കിൽ അതും. ഞങ്ങളുടെ ടീം സെറ്റ് ചെയ്തു തരും.",
        "hindi": "क्या आप अपनी डेली रिपोर्ट पर कंपनी का नाम, लोगो और GSTIN चाहते हैं? अपने *लेटरहेड या विज़िटिंग कार्ड* की फोटो भेजें, और *लोगो* हो तो वह भी। हमारी टीम इसे सेट कर देगी।",
        "hinglish": "Daily report par company ka naam, logo aur GSTIN chahiye? *Letterhead ya visiting card* ki photo bhejo, aur *logo* ho to woh bhi. Hamari team set kar degi.",
    },
    "setup.skip": {
        "english": "Skip",
        "manglish": "Venda",
        "malayalam": "വേണ്ട",
        "hindi": "छोड़ें",
        "hinglish": "Skip",
    },
    "setup.branding_received": {
        "english": "👍 Got it. Our team will add this to your reports, usually within a day. Send more photos now if you have them.",
        "manglish": "👍 Kitti. Njangalude team ithu ningalude report-il cherkkum, mikkavarum oru divasathinullil. Kooduthal photo undenkil ippo ayakku.",
        "malayalam": "👍 കിട്ടി. ഞങ്ങളുടെ ടീം ഇത് നിങ്ങളുടെ റിപ്പോർട്ടിൽ ചേർക്കും, സാധാരണ ഒരു ദിവസത്തിനുള്ളിൽ. കൂടുതൽ ഫോട്ടോ ഉണ്ടെങ്കിൽ ഇപ്പോൾ അയക്കൂ.",
        "hindi": "👍 मिल गया। हमारी टीम इसे आपकी रिपोर्ट में जोड़ देगी, आमतौर पर एक दिन में। और फोटो हों तो अभी भेजें।",
        "hinglish": "👍 Mil gaya. Hamari team ise aapki report mein jod degi, aam taur par ek din mein. Aur photo ho to abhi bhejo.",
    },
    "setup.branding_more": {
        "english": "👍 Added.",
        "manglish": "👍 Cherthu.",
        "malayalam": "👍 ചേർത്തു.",
        "hindi": "👍 जोड़ दिया।",
        "hinglish": "👍 Jod diya.",
    },
    "setup.branding_skipped": {
        "english": "No problem. You can send your letterhead any time later.",
        "manglish": "Kuzhappamilla. Letterhead pinne eppo venamenkilum ayakkaam.",
        "malayalam": "കുഴപ്പമില്ല. ലെറ്റർഹെഡ് പിന്നീട് എപ്പോൾ വേണമെങ്കിലും അയക്കാം.",
        "hindi": "कोई बात नहीं। लेटरहेड बाद में कभी भी भेज सकते हैं।",
        "hinglish": "Koi baat nahi. Letterhead baad mein kabhi bhi bhej sakte ho.",
    },
    "setup.branding_done": {
        "english": "✅ Your letterhead is set up. Your next daily report will show your company details.",
        "manglish": "✅ Letterhead set aayi. Adutha daily report-il ningalude company details kaanaam.",
        "malayalam": "✅ ലെറ്റർഹെഡ് സെറ്റ് ആയി. അടുത്ത ദിവസ റിപ്പോർട്ടിൽ നിങ്ങളുടെ കമ്പനി വിവരങ്ങൾ കാണാം.",
        "hindi": "✅ आपका लेटरहेड सेट हो गया। अगली डेली रिपोर्ट में आपकी कंपनी की जानकारी दिखेगी।",
        "hinglish": "✅ Letterhead set ho gaya. Agli daily report mein aapki company details dikhengi.",
    },
    "setup.ask_report_time": {
        "english": "Your daily report goes out by *{current}*. Want it at a different time?",
        "manglish": "Ningalude daily report *{current}*-nu munpu pokum. Vere samayam venamo?",
        "malayalam": "നിങ്ങളുടെ ദിവസ റിപ്പോർട്ട് *{current}*-ന് മുമ്പ് പോകും. വേറെ സമയം വേണോ?",
        "hindi": "आपकी डेली रिपोर्ट *{current}* तक जाती है। कोई और समय चाहिए?",
        "hinglish": "Aapki daily report *{current}* tak jaati hai. Koi aur time chahiye?",
    },
    "setup.keep_time": {
        "english": "Keep {time}",
        "manglish": "{time} mathi",
        "malayalam": "{time} മതി",
        "hindi": "{time} ही रखें",
        "hinglish": "{time} hi rakho",
    },
    "setup.report_time_set": {
        "english": "✅ Done. Your daily report will go out by *{time}*.",
        "manglish": "✅ Sheri. Daily report ini *{time}*-nu munpu pokum.",
        "malayalam": "✅ ശരി. ദിവസ റിപ്പോർട്ട് ഇനി *{time}*-ന് മുമ്പ് പോകും.",
        "hindi": "✅ हो गया। आपकी डेली रिपोर्ट अब *{time}* तक जाएगी।",
        "hinglish": "✅ Ho gaya. Daily report ab *{time}* tak jayegi.",
    },
    "setup.report_time_kept": {
        "english": "👍 Keeping *{time}*.",
        "manglish": "👍 *{time}* thanne.",
        "malayalam": "👍 *{time}* തന്നെ.",
        "hindi": "👍 *{time}* ही रहेगा।",
        "hinglish": "👍 *{time}* hi rahega.",
    },
    "setup.ask_more_sites": {
        "english": "Working on another site too? I can make a report for each site.",
        "manglish": "Vere site-ilum work undo? Oro site-num report undaakkaam.",
        "malayalam": "വേറെ സൈറ്റിലും പണി ഉണ്ടോ? ഓരോ സൈറ്റിനും റിപ്പോർട്ട് ഉണ്ടാക്കാം.",
        "hindi": "क्या किसी और साइट पर भी काम चल रहा है? मैं हर साइट की अलग रिपोर्ट बना सकता हूँ।",
        "hinglish": "Kisi aur site par bhi kaam chal raha hai? Main har site ki alag report bana sakta hoon.",
    },
    "setup.add_site": {
        "english": "Add a site",
        "manglish": "Site cherkku",
        "malayalam": "സൈറ്റ് ചേർക്കൂ",
        "hindi": "साइट जोड़ें",
        "hinglish": "Site jodo",
    },
    "setup.no": {
        "english": "No",
        "manglish": "Illa",
        "malayalam": "ഇല്ല",
        "hindi": "नहीं",
        "hinglish": "Nahi",
    },
    "setup.ask_site_project": {
        "english": "Which project is the new site for?",
        "manglish": "Puthiya site ethu project-inu aanu?",
        "malayalam": "പുതിയ സൈറ്റ് ഏത് പ്രോജക്റ്റിനാണ്?",
        "hindi": "नई साइट किस प्रोजेक्ट के लिए है?",
        "hinglish": "Nayi site kis project ke liye hai?",
    },
    "setup.ask_time_scope": {
        "english": "Use *{time}* for which projects?",
        "manglish": "*{time}* ethu project-inu venam?",
        "malayalam": "*{time}* ഏത് പ്രോജക്റ്റിന് വേണം?",
        "hindi": "*{time}* किन प्रोजेक्ट्स के लिए?",
        "hinglish": "*{time}* kin projects ke liye?",
    },
    "setup.all_projects": {
        "english": "All projects",
        "manglish": "Ella projects",
        "malayalam": "എല്ലാ പ്രോജക്റ്റും",
        "hindi": "सभी प्रोजेक्ट",
        "hinglish": "Sab projects",
    },
    "setup.report_time_set_for": {
        "english": "✅ Done. *{project}*'s daily report will go out by *{time}*.",
        "manglish": "✅ Sheri. *{project}*-inte daily report ini *{time}*-nu munpu pokum.",
        "malayalam": "✅ ശരി. *{project}*-ന്റെ ദിവസ റിപ്പോർട്ട് ഇനി *{time}*-ന് മുമ്പ് പോകും.",
        "hindi": "✅ हो गया। *{project}* की डेली रिपोर्ट अब *{time}* तक जाएगी।",
        "hinglish": "✅ Ho gaya. *{project}* ki daily report ab *{time}* tak jayegi.",
    },
    "setup.no_more_sites": {
        "english": "👍 Got it. Tell me any time you start a new site.",
        "manglish": "👍 Sheri. Puthiya site thudangumbol eppo venamenkilum parayu.",
        "malayalam": "👍 ശരി. പുതിയ സൈറ്റ് തുടങ്ങുമ്പോൾ എപ്പോൾ വേണമെങ്കിലും പറയൂ.",
        "hindi": "👍 ठीक है। नई साइट शुरू हो तो कभी भी बताइए।",
        "hinglish": "👍 Theek hai. Nayi site shuru ho to kabhi bhi batao.",
    },
    "setup.expired": {
        "english": "That question has expired.",
        "manglish": "Aa chodyam kazhinju poyi.",
        "malayalam": "ആ ചോദ്യം കഴിഞ്ഞുപോയി.",
        "hindi": "वह सवाल अब पुराना हो गया।",
        "hinglish": "Woh sawaal ab purana ho gaya.",
    },
    "setup.report_time_owner_only": {
        "english": "Only the company owner can change the daily report time. Ask them, or they can do it from the dashboard.",
        "manglish": "Daily report samayam company owner-inu maathrame maattaan pattoo. Avarodu chodikku, allenkil avar dashboard-il ninnu maattaam.",
        "malayalam": "ദിവസ റിപ്പോർട്ടിന്റെ സമയം കമ്പനി ഉടമയ്ക്ക് മാത്രമേ മാറ്റാൻ പറ്റൂ. അവരോട് ചോദിക്കൂ, അല്ലെങ്കിൽ അവർക്ക് ഡാഷ്‌ബോർഡിൽ നിന്ന് മാറ്റാം.",
        "hindi": "डेली रिपोर्ट का समय सिर्फ़ कंपनी के मालिक बदल सकते हैं। उनसे कहिए, या वे डैशबोर्ड से बदल सकते हैं।",
        "hinglish": "Daily report ka time sirf company owner badal sakte hain. Unse kaho, ya woh dashboard se badal sakte hain.",
    },
    "setup.report_time_pick": {
        "english": "Tap *{time}* below to change it.",
        "manglish": "Maattaan thaazhe *{time}* tap cheyyu.",
        "malayalam": "മാറ്റാൻ താഴെ *{time}* ടാപ്പ് ചെയ്യൂ.",
        "hindi": "बदलने के लिए नीचे *{time}* दबाएँ।",
        "hinglish": "Badalne ke liye neeche *{time}* tap karo.",
    },
    "setup.report_time_choices": {
        "english": "The report can go out at 7 pm, 8 pm or 9 pm.",
        "manglish": "Report 7 pm, 8 pm allenkil 9 pm-nu pokaam.",
        "malayalam": "റിപ്പോർട്ട് 7 pm, 8 pm അല്ലെങ്കിൽ 9 pm-ന് പോകാം.",
        "hindi": "रिपोर्ट 7 pm, 8 pm या 9 pm पर जा सकती है।",
        "hinglish": "Report 7 pm, 8 pm ya 9 pm par ja sakti hai.",
    },
    "setup.choose": {
        "english": "Choose",
        "manglish": "Thiranjedukku",
        "malayalam": "തിരഞ്ഞെടുക്കൂ",
        "hindi": "चुनें",
        "hinglish": "Chuno",
    },
    "start.ask": {
        "english": "How would you like to start? It only changes how much Mesiri explains, here and on the dashboard. You can change it any time.",
        "manglish": "Engane thudanganam? Mesiri ethra explain cheyyanam ennu maathram aanu ithu maattunnathu, ivideyum dashboard-ilum. Eppo venamenkilum maattaam.",
        "malayalam": "എങ്ങനെ തുടങ്ങണം? Mesiri എത്ര വിശദീകരിക്കണം എന്നത് മാത്രമാണ് ഇത് മാറ്റുന്നത്, ഇവിടെയും ഡാഷ്‌ബോർഡിലും. എപ്പോൾ വേണമെങ്കിലും മാറ്റാം.",
        "hindi": "आप कैसे शुरू करना चाहेंगे? इससे सिर्फ़ यह बदलता है कि Mesiri कितना समझाए, यहाँ और डैशबोर्ड पर। आप इसे कभी भी बदल सकते हैं।",
        "hinglish": "Aap kaise shuru karna chahoge? Isse sirf yeh badalta hai ki Mesiri kitna samjhaye, yahan aur dashboard par. Kabhi bhi badal sakte ho.",
    },
    # UX-22: new to construction too (the dashboard explains the site words and the work itself).
    "start.new_to_construction.title": {
        "english": "New to construction",
        "manglish": "Construction puthiyathu",
        "malayalam": "കൺസ്ട്രക്ഷൻ പുതിയതാണ്",
        "hindi": "कंस्ट्रक्शन में नया हूँ",
        "hinglish": "Construction mein naya",
    },
    "start.new_to_construction.hint": {
        "english": "Explain the site words too",
        "manglish": "Site vaakkukalum explain cheyyu",
        "malayalam": "സൈറ്റിലെ വാക്കുകളും വിശദീകരിക്കൂ",
        "hindi": "साइट के शब्द भी समझाइए",
        "hinglish": "Site ke words bhi samjhao",
    },
    "start.guided.title": {
        "english": "Step by step",
        "manglish": "Step by step",
        "malayalam": "ഘട്ടം ഘട്ടമായി",
        "hindi": "कदम दर कदम",
        "hinglish": "Step by step",
    },
    "start.guided.hint": {
        "english": "I know construction; new to apps",
        "manglish": "Ithupole ullathu aadyamaayi aanu",
        "malayalam": "ഇതുപോലുള്ളത് ആദ്യമായാണ്",
        "hindi": "मैं ऐसे टूल पहली बार इस्तेमाल कर रहा हूँ",
        "hinglish": "Aise tools pehli baar use kar raha hoon",
    },
    "start.bring_data.title": {
        "english": "Bring my Excel or paper",
        "manglish": "Ente Excel/paper data",
        "malayalam": "എന്റെ Excel/പേപ്പർ",
        "hindi": "मेरा Excel या कागज़",
        "hinglish": "Mera Excel ya paper",
    },
    "start.bring_data.hint": {
        "english": "Help me bring my data in",
        "manglish": "Ente data kondu varaan sahaayikku",
        "malayalam": "എന്റെ ഡാറ്റ കൊണ്ടുവരാൻ സഹായിക്കൂ",
        "hindi": "मेरा डेटा लाने में मदद करें",
        "hinglish": "Mera data laane mein help karo",
    },
    "start.switching.title": {
        "english": "Used other software",
        "manglish": "Vere software arinjitund",
        "malayalam": "വേറെ സോഫ്റ്റ്‌വെയർ",
        "hindi": "दूसरा सॉफ़्टवेयर चलाया",
        "hinglish": "Doosra software use kiya",
    },
    "start.switching.hint": {
        "english": "Show me where things are",
        "manglish": "Ellaam evide aanu ennu kaanikku",
        "malayalam": "എല്ലാം എവിടെയാണെന്ന് കാണിക്കൂ",
        "hindi": "दिखाइए कि क्या कहाँ है",
        "hinglish": "Dikhao kya kahan hai",
    },
    "start.free.title": {
        "english": "I'll find my way",
        "manglish": "Njan nokkikkolaam",
        "malayalam": "ഞാൻ നോക്കിക്കോളാം",
        "hindi": "मैं खुद देख लूँगा",
        "hinglish": "Main khud dekh lunga",
    },
    "start.free.hint": {
        "english": "No tips",
        "manglish": "Tips venda",
        "malayalam": "ടിപ്പുകൾ വേണ്ട",
        "hindi": "टिप्स नहीं चाहिए",
        "hinglish": "Tips nahi chahiye",
    },
    "start.new_to_construction.reply": {
        "english": "👍 I'll explain as we go, site words too. Every day, just tell me what happened at site: *6 masons, 4 helpers, slab shuttering done*. Text, voice note or photo. On the dashboard, each page shows you around and the ? explains every word on it.",
        "manglish": "👍 Njan oppam explain cheyyaam, site vaakkukalum. Ella divasavum site-il enthu nadannu ennu parayu: *6 mason, 4 helper, slab shuttering kazhinju*. Text, voice note, photo ethum mathi. Dashboard-il oro page-um ningale chuttikkaanikkum, mukalile ? athile oro vaakkum explain cheyyum.",
        "malayalam": "👍 ഞാൻ കൂടെ വിശദീകരിക്കാം, സൈറ്റിലെ വാക്കുകളും. എല്ലാ ദിവസവും സൈറ്റിൽ എന്ത് നടന്നു എന്ന് പറയൂ: *6 മേസൺ, 4 ഹെൽപ്പർ, സ്ലാബ് ഷട്ടറിംഗ് കഴിഞ്ഞു*. ടെക്സ്റ്റ്, വോയ്സ് നോട്ട്, ഫോട്ടോ ഏതും മതി. ഡാഷ്‌ബോർഡിൽ ഓരോ പേജും നിങ്ങളെ ചുറ്റിക്കാണിക്കും, മുകളിലെ ? അതിലെ ഓരോ വാക്കും വിശദീകരിക്കും.",
        "hindi": "👍 मैं साथ-साथ समझाऊँगा, साइट के शब्द भी। हर दिन साइट पर क्या हुआ, बस बताइए: *6 मिस्त्री, 4 हेल्पर, स्लैब शटरिंग हो गई*। टेक्स्ट, वॉइस नोट या फोटो, कुछ भी चलेगा। डैशबोर्ड पर हर पेज आपको घुमाकर दिखाएगा, और ऊपर का ? उस पर हर शब्द समझाएगा।",
        "hinglish": "👍 Main saath-saath samjhaunga, site ke words bhi. Har din site par kya hua, bas batao: *6 mistri, 4 helper, slab shuttering ho gayi*. Text, voice note ya photo, kuch bhi chalega. Dashboard par har page aapko ghuma ke dikhayega, aur upar ka ? us par har word samjhayega.",
    },
    "start.guided.reply": {
        "english": "👍 Step by step it is. Every day, just tell me what happened at site, the way you'd tell a colleague: *6 masons, 4 helpers, slab shuttering done, cement over*. Text, voice note or photo. Every evening I make the daily report from it. On the dashboard, each page explains itself the first time.",
        "manglish": "👍 Step by step aakkaam. Ella divasavum site-il enthu nadannu ennu oru colleague-inodu parayunna pole ivide parayu: *6 mason, 4 helper, slab shuttering kazhinju, cement theernnu*. Text, voice note, photo ethum mathi. Ella vaikunneravum athil ninnu daily report undaakkum. Dashboard-il oro page-um aadyam thurakkumbol athu enthinaanennu parayum.",
        "malayalam": "👍 ഘട്ടം ഘട്ടമായി ചെയ്യാം. എല്ലാ ദിവസവും സൈറ്റിൽ എന്ത് നടന്നു എന്ന് ഒരു സഹപ്രവർത്തകനോട് പറയുന്നതുപോലെ ഇവിടെ പറയൂ: *6 മേസൺ, 4 ഹെൽപ്പർ, സ്ലാബ് ഷട്ടറിംഗ് കഴിഞ്ഞു, സിമന്റ് തീർന്നു*. ടെക്സ്റ്റ്, വോയ്സ് നോട്ട്, ഫോട്ടോ ഏതും മതി. എല്ലാ വൈകുന്നേരവും അതിൽ നിന്ന് ദിവസ റിപ്പോർട്ട് ഉണ്ടാക്കും. ഡാഷ്‌ബോർഡിൽ ഓരോ പേജും ആദ്യം തുറക്കുമ്പോൾ അത് എന്തിനാണെന്ന് പറയും.",
        "hindi": "👍 कदम दर कदम चलेंगे। हर दिन साइट पर क्या हुआ, यहाँ वैसे ही बताइए जैसे किसी साथी को बताते हैं: *6 मिस्त्री, 4 हेल्पर, स्लैब शटरिंग हो गई, सीमेंट खत्म*। टेक्स्ट, वॉइस नोट या फोटो, कुछ भी चलेगा। हर शाम मैं उससे डेली रिपोर्ट बनाऊँगा। डैशबोर्ड पर हर पेज पहली बार खुलने पर बताएगा कि वह किस लिए है।",
        "hinglish": "👍 Step by step chalenge. Har din site par kya hua, yahan waise hi batao jaise kisi saathi ko batate ho: *6 mistri, 4 helper, slab shuttering ho gayi, cement khatam*. Text, voice note ya photo, kuch bhi chalega. Har shaam main usse daily report banaunga. Dashboard par har page pehli baar khulne par batayega ki woh kis liye hai.",
    },
    "start.bring_data.reply": {
        "english": "👍 To bring your lists in, open *Bring your data* on the dashboard: your materials and vendors Excel, and your BOQ. Each one shows there once it is in.",
        "manglish": "👍 Ningalude list-ukal kondu varaan dashboard-il *Bring your data* thurakku: materials, vendors Excel, pinne BOQ. Oronnum vannaal avide kaanikkum.",
        "malayalam": "👍 നിങ്ങളുടെ ലിസ്റ്റുകൾ കൊണ്ടുവരാൻ ഡാഷ്‌ബോർഡിൽ *Bring your data* തുറക്കൂ: മെറ്റീരിയലുകളുടെയും വെണ്ടർമാരുടെയും Excel, പിന്നെ BOQ. ഓരോന്നും വന്നാൽ അവിടെ കാണിക്കും.",
        "hindi": "👍 अपनी लिस्टें लाने के लिए डैशबोर्ड पर *Bring your data* खोलें: मटीरियल और वेंडर की Excel, और आपका BOQ। हर चीज़ आने पर वहाँ दिखेगी।",
        "hinglish": "👍 Apni lists laane ke liye dashboard par *Bring your data* kholo: materials aur vendors ki Excel, aur aapka BOQ. Har cheez aane par wahan dikhegi.",
    },
    "start.switching.reply": {
        "english": "👍 On the dashboard, the sidebar follows a project's life: Plan, Site, Buy, Money. Search (Ctrl K) finds any page, and the ? at the top says what each page is for. Your site team only needs WhatsApp.",
        "manglish": "👍 Dashboard-il sidebar oru project nadakkunna kramathil aanu: Plan, Site, Buy, Money. Search (Ctrl K) ethu page-um kandupidikkum, mukalile ? oro page enthinaanennu parayum. Ningalude site team-inu WhatsApp maathram mathi.",
        "malayalam": "👍 ഡാഷ്‌ബോർഡിലെ സൈഡ്‌ബാർ ഒരു പ്രോജക്റ്റ് നടക്കുന്ന ക്രമത്തിലാണ്: Plan, Site, Buy, Money. Search (Ctrl K) ഏത് പേജും കണ്ടുപിടിക്കും, മുകളിലെ ? ഓരോ പേജും എന്തിനാണെന്ന് പറയും. നിങ്ങളുടെ സൈറ്റ് ടീമിന് WhatsApp മാത്രം മതി.",
        "hindi": "👍 डैशबोर्ड का साइडबार प्रोजेक्ट के क्रम में है: Plan, Site, Buy, Money। Search (Ctrl K) कोई भी पेज ढूँढ देता है, और ऊपर का ? बताता है कि हर पेज किस लिए है। आपकी साइट टीम को सिर्फ़ WhatsApp चाहिए।",
        "hinglish": "👍 Dashboard ka sidebar project ke kram mein hai: Plan, Site, Buy, Money. Search (Ctrl K) koi bhi page dhoondh deta hai, aur upar ka ? batata hai ki har page kis liye hai. Aapki site team ko sirf WhatsApp chahiye.",
    },
    "start.free.reply": {
        "english": "👍 Got it, no tips. Message me any time.",
        "manglish": "👍 Sheri, tips illa. Eppo venamenkilum message cheyyu.",
        "malayalam": "👍 ശരി, ടിപ്പുകൾ ഇല്ല. എപ്പോൾ വേണമെങ്കിലും മെസേജ് ചെയ്യൂ.",
        "hindi": "👍 ठीक है, कोई टिप नहीं। कभी भी मैसेज कीजिए।",
        "hinglish": "👍 Theek hai, koi tips nahi. Kabhi bhi message karo.",
    },
    "tip.voice": {
        "english": "💡 Tip: a voice note works too. Just say what happened at site, in your own language, and I'll write it down.",
        "manglish": "💡 Tip: voice note-um mathi. Site-il enthu nadannu ennu ningalude bhashayil paranjaal mathi, njan ezhuthikkolaam.",
        "malayalam": "💡 ടിപ്പ്: വോയ്സ് നോട്ടും മതി. സൈറ്റിൽ എന്ത് നടന്നു എന്ന് നിങ്ങളുടെ ഭാഷയിൽ പറഞ്ഞാൽ മതി, ഞാൻ എഴുതിക്കൊള്ളാം.",
        "hindi": "💡 टिप: वॉइस नोट भी चलेगा। साइट पर क्या हुआ, अपनी भाषा में बोल दीजिए, मैं लिख लूँगा।",
        "hinglish": "💡 Tip: voice note bhi chalega. Site par kya hua, apni bhasha mein bol do, main likh lunga.",
    },
    "tip.ask": {
        "english": "💡 Tip: ask me anything about your sites, like *What happened at the sites today?*",
        "manglish": "💡 Tip: site-ine patti enthum chodikkaam, *Innu site-il enthokke nadannu?* pole.",
        "malayalam": "💡 ടിപ്പ്: സൈറ്റിനെപ്പറ്റി എന്തും ചോദിക്കാം, *ഇന്ന് സൈറ്റിൽ എന്തൊക്കെ നടന്നു?* പോലെ.",
        "hindi": "💡 टिप: अपनी साइट के बारे में कुछ भी पूछिए, जैसे *आज साइट पर क्या हुआ?*",
        "hinglish": "💡 Tip: apni site ke baare mein kuch bhi pucho, jaise *Aaj site par kya hua?*",
    },
    "tip.photo": {
        "english": "💡 Tip: send a photo of the work with a line, like *Plastering done on the 2nd floor*, and it goes in the site log and the report.",
        "manglish": "💡 Tip: work-inte photo oru line-oodu koode ayakku, *2nd floor plastering kazhinju* pole. Athu site log-ilum report-ilum varum.",
        "malayalam": "💡 ടിപ്പ്: പണിയുടെ ഫോട്ടോ ഒരു വരിയോടൊപ്പം അയക്കൂ, *2nd floor പ്ലാസ്റ്ററിംഗ് കഴിഞ്ഞു* പോലെ. അത് സൈറ്റ് ലോഗിലും റിപ്പോർട്ടിലും വരും.",
        "hindi": "💡 टिप: काम की फोटो एक लाइन के साथ भेजिए, जैसे *दूसरी मंज़िल पर प्लास्टर हो गया*। वह साइट लॉग और रिपोर्ट में आ जाएगी।",
        "hinglish": "💡 Tip: kaam ki photo ek line ke saath bhejo, jaise *2nd floor plaster ho gaya*. Woh site log aur report mein aa jayegi.",
    },
    "tip.contact": {
        "english": "💡 Tip: to add your supervisor, share their WhatsApp contact with me here. I'll add them and tell them how to report.",
        "manglish": "💡 Tip: supervisor-ine cherkkaan avarude WhatsApp contact ivide share cheyyu. Njan cherthu, engane report cheyyanam ennu avarodu parayaam.",
        "malayalam": "💡 ടിപ്പ്: സൂപ്പർവൈസറെ ചേർക്കാൻ അവരുടെ WhatsApp കോൺടാക്റ്റ് ഇവിടെ ഷെയർ ചെയ്യൂ. ഞാൻ ചേർത്ത്, എങ്ങനെ റിപ്പോർട്ട് ചെയ്യണമെന്ന് അവരോട് പറയാം.",
        "hindi": "💡 टिप: अपने सुपरवाइज़र को जोड़ने के लिए उनका WhatsApp कॉन्टैक्ट यहाँ शेयर कीजिए। मैं उन्हें जोड़कर बता दूँगा कि रिपोर्ट कैसे करनी है।",
        "hinglish": "💡 Tip: supervisor ko jodne ke liye unka WhatsApp contact yahan share karo. Main unhe jodkar bata dunga ki report kaise karni hai.",
    },
    "tip.report": {
        "english": "💡 Tip: want today's report before the evening? Just say *Send today's report*.",
        "manglish": "💡 Tip: innathe report vaikunneram aakum munpu venamo? *Innathe report ayakku* ennu paranjaal mathi.",
        "malayalam": "💡 ടിപ്പ്: ഇന്നത്തെ റിപ്പോർട്ട് വൈകുന്നേരത്തിന് മുമ്പ് വേണോ? *ഇന്നത്തെ റിപ്പോർട്ട് അയക്കൂ* എന്ന് പറഞ്ഞാൽ മതി.",
        "hindi": "💡 टिप: आज की रिपोर्ट शाम से पहले चाहिए? बस कहिए *आज की रिपोर्ट भेजो*।",
        "hinglish": "💡 Tip: aaj ki report shaam se pehle chahiye? Bas bolo *Aaj ki report bhejo*.",
    },
    "tip.bring_data": {
        "english": "💡 Tip: your materials Excel and your BOQ go in from *Bring your data* on the dashboard. You see every row before anything is saved.",
        "manglish": "💡 Tip: materials Excel-um BOQ-um dashboard-ile *Bring your data*-il ninnu kayattaam. Save aakum munpu oro row-um kaanaam.",
        "malayalam": "💡 ടിപ്പ്: മെറ്റീരിയൽ Excel-ഉം BOQ-ഉം ഡാഷ്‌ബോർഡിലെ *Bring your data*-യിൽ നിന്ന് കയറ്റാം. സേവ് ആകുന്നതിന് മുമ്പ് ഓരോ വരിയും കാണാം.",
        "hindi": "💡 टिप: मटीरियल की Excel और BOQ डैशबोर्ड पर *Bring your data* से डालिए। सेव होने से पहले हर लाइन दिख जाती है।",
        "hinglish": "💡 Tip: materials ki Excel aur BOQ dashboard par *Bring your data* se daalo. Save hone se pehle har row dikh jaati hai.",
    },
    "tip.stop": {
        "english": "Say *no more tips* any time to stop these.",
        "manglish": "Ithu nirthaan eppo venamenkilum *tips venda* ennu parayu.",
        "malayalam": "ഇത് നിർത്താൻ എപ്പോൾ വേണമെങ്കിലും *ടിപ്പുകൾ വേണ്ട* എന്ന് പറയൂ.",
        "hindi": "इन्हें रोकने के लिए कभी भी *अब टिप्स नहीं* कहिए।",
        "hinglish": "Inhe rokne ke liye kabhi bhi *ab tips nahi* bolo.",
    },
}


def say(key: str, language: str, **values: str) -> str:
    """The line ``key`` in ``language`` (English when it has none), filled in."""
    lines = LINES[key]
    return lines.get(language, lines["english"]).format(**values)
