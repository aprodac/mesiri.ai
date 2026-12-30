"""DOC-02: what the new-revision message says, and the file's name in the chat."""

from mesiri.domains.documents.revisions import file_name, message


def _doc(**x):
    return {"number": "S-101", "title": "Column layout", "revision": "C", **x}


def test_it_names_both_revisions():
    assert message(_doc(), "B", "Green Villa") == (
        "📐 *New drawing: S-101 Column layout rev C*\nGreen Villa. Rev B is out of date: use rev C.")


def test_without_letters_it_still_reads():
    assert message(_doc(revision=None, number=None), None, "P") == (
        "📐 *New drawing: Column layout*\nP. The earlier one is out of date: use this one.")


def test_the_file_name_is_one_whatsapp_takes():
    assert file_name(_doc()) == "S-101 rev C.pdf"
    name = file_name(_doc(number="STR/GA/" + "x" * 90))
    assert "/" not in name and len(name) <= 80 and name.endswith(".pdf")


def test_manglish_and_malayalam_keep_the_drawings_name_and_revisions():
    assert message(_doc(), "B", "Green Villa", "manglish") == (
        "📐 *Puthiya drawing: S-101 Column layout rev C*\nGreen Villa. Rev B ini upayogikkaruthu: rev C upayogikkuka.")
    note = message(_doc(), None, "Green Villa", "malayalam")
    assert "S-101 Column layout rev C" in note and "പഴയ ഡ്രോയിങ് ഇനി ഉപയോഗിക്കരുത്: rev C" in note
