"""What the phone build itself must and must not contain.

The screens are Android resources, so no Python test can render them — but the
two promises the operator asked for are readable as text, and they are the kind
that a later "helpful" edit silently undoes: the server address must not be
typeable, and the launcher icon must be the company mark.
"""

import re
from pathlib import Path

ANDROID = Path(__file__).resolve().parent.parent / "android"
RES = ANDROID / "app" / "src" / "main" / "res"
JAVA = ANDROID / "app" / "src" / "main" / "java" / "com" / "cortoba" / "warehouse"


class TestTheServerAddressCannotBeTyped:
    def test_the_sign_in_screen_has_no_address_field(self):
        layout = (RES / "layout" / "activity_login.xml").read_text(encoding="utf-8")

        assert "serverInput" not in layout
        assert "textUri" not in layout

    def test_no_screen_offers_to_change_it(self):
        for path in RES.glob("layout/*.xml"):
            text = path.read_text(encoding="utf-8")
            assert "server_label" not in text, path.name

    def test_the_session_reads_the_address_from_the_build(self):
        source = (JAVA / "Session.kt").read_text(encoding="utf-8")

        assert "val baseUrl: String = BuildConfig.DEFAULT_BASE_URL" in source
        # No setter and no stored copy: an old value cannot outlive the build.
        assert 'prefs.getString("base_url"' not in source
        assert "var baseUrl" not in source


class TestTheIconIsTheCompanyMark:
    def test_the_launcher_icon_exists_at_every_density(self):
        for density in ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"):
            icon = RES / f"mipmap-{density}" / "ic_launcher.png"
            assert icon.exists(), icon
            assert icon.stat().st_size > 1000, icon

    def test_newer_android_gets_an_adaptive_icon_of_the_same_mark(self):
        adaptive = (RES / "mipmap-anydpi-v26" / "ic_launcher.xml").read_text(
            encoding="utf-8"
        )

        assert "@drawable/ic_launcher_foreground" in adaptive
        assert "@drawable/ic_launcher_background" in adaptive
        for density in ("mdpi", "xxxhdpi"):
            assert (RES / f"drawable-{density}" / "ic_launcher_foreground.png").exists()

    def test_the_sign_in_screen_shows_it(self):
        layout = (RES / "layout" / "activity_login.xml").read_text(encoding="utf-8")

        assert 'android:src="@drawable/app_logo"' in layout
        assert (RES / "drawable-xxxhdpi" / "app_logo.png").exists()


class TestTheBuildNumberGrows:
    def test_the_version_code_is_above_the_published_build(self):
        gradle = (ANDROID / "app" / "build.gradle.kts").read_text(encoding="utf-8")

        code = int(re.search(r"versionCode\s*=\s*(\d+)", gradle).group(1))
        # Build 1 is the published one; a build that does not grow is never
        # offered to a phone that already has it.
        assert code >= 2


class TestTheQuantityIsTypedAsWellAsStepped:
    """The operator asked for the field, not only the + and − buttons.

    The row is a resource, so what is checked here is its shape: an editable
    number field between the two buttons, read through one parser that also
    understands an Arabic keyboard's digits.
    """

    def _row(self):
        return (RES / "layout" / "row_draft_line.xml").read_text(encoding="utf-8")

    def _quantity_element(self):
        layout = self._row()
        tag = re.search(r'<([\w.]+)\s[^>]*android:id="@\+id/lineQty"', layout)
        assert tag, "the line row lost its quantity field"
        block = layout[tag.start(): layout.index("/>", tag.start())]
        return tag.group(1), block

    def test_the_quantity_is_an_editable_number(self):
        tag, block = self._quantity_element()

        assert tag == "EditText", tag
        assert 'android:inputType="number"' in block

    def test_the_two_buttons_are_still_there(self):
        layout = self._row()

        assert 'android:id="@+id/lineMinus"' in layout
        assert 'android:id="@+id/linePlus"' in layout

    def test_the_screen_reads_what_was_typed(self):
        source = (JAVA / "NewDocumentActivity.kt").read_text(encoding="utf-8")

        assert "row.lineQty.doAfterTextChanged" in source
        assert "QuantityText.parse" in source
        # Leaving the field must not leave an empty or zero quantity behind.
        assert "commitQuantity" in source

    def test_a_blank_field_is_not_zero(self):
        source = (JAVA / "Documents.kt").read_text(encoding="utf-8")

        assert "object QuantityText" in source
        assert "?.takeIf { it > 0 }" in source


class TestTheArabicNameIsShown:
    """The operator reads the article in Arabic, so it is on the row and the review."""

    def test_the_server_answers_with_it(self):
        source = (JAVA / "Documents.kt").read_text(encoding="utf-8")

        assert 'arabicName = json.optString("arabic_name")' in source
        assert "val arabicName: String" in source

    def test_the_line_row_shows_it(self):
        layout = (RES / "layout" / "row_draft_line.xml").read_text(encoding="utf-8")

        assert 'android:id="@+id/lineArabic"' in layout

    def test_the_entry_screen_fills_it(self):
        source = (JAVA / "NewDocumentActivity.kt").read_text(encoding="utf-8")

        assert "row.lineArabic.text = line.arabicName" in source
        # An item without one must not show an empty bold line.
        assert "lineArabic.visibility" in source

    def test_the_review_screen_shows_it(self):
        source = (JAVA / "ReviewActivity.kt").read_text(encoding="utf-8")

        assert "line.arabicName" in source
