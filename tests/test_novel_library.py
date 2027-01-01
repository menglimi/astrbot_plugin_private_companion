from pathlib import Path
from tempfile import TemporaryDirectory
import io
import unittest
import zipfile

from companion_v2.together.novel_library import NovelLibrary, _decode_text


class NovelLibraryTests(unittest.TestCase):
    @staticmethod
    def _epub_bytes(chapters: list[tuple[str, bytes]]) -> bytes:
        buffer = io.BytesIO()
        manifest = "".join(
            f'<item id="chapter-{index}" href="{name}" media-type="application/xhtml+xml"/>'
            for index, (name, _) in enumerate(chapters, start=1)
        )
        spine = "".join(f'<itemref idref="chapter-{index}"/>' for index in range(1, len(chapters) + 1))
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "META-INF/container.xml",
                '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>',
            )
            archive.writestr(
                "OEBPS/content.opf",
                '<package><metadata><title>测试书</title></metadata>'
                f"<manifest>{manifest}</manifest><spine>{spine}</spine></package>",
            )
            for name, data in chapters:
                archive.writestr(f"OEBPS/{name}", data)
        return buffer.getvalue()

    def test_role_reading_chapters_preserve_the_imported_chapter_text(self):
        with TemporaryDirectory(prefix="novel-library-") as directory:
            library = NovelLibrary(Path(directory))
            book = library.import_bytes(
                "story.txt",
                "第一章\n河边的风很轻。\n她停下脚步。\n第二章\n天已经亮了。".encode("utf-8"),
            )

            chapters = library.reading_chapters(book["id"])

        self.assertEqual(
            chapters,
            [
                {"chapter_index": 0, "title": "第一章", "content": "河边的风很轻。\n她停下脚步。"},
                {"chapter_index": 1, "title": "第二章", "content": "天已经亮了。"},
            ],
        )

    def test_role_reading_chapters_enforce_the_character_limit(self):
        with TemporaryDirectory(prefix="novel-library-") as directory:
            library = NovelLibrary(Path(directory))
            book = library.import_bytes(
                "story.txt",
                "第一章\n河边的风很轻。\n她停下脚步。".encode("utf-8"),
            )

            chapters = library.reading_chapters(book["id"])
            exact_limit = len(chapters[0]["content"])
            within_limit = library.reading_chapters(book["id"], max_chars=exact_limit)
            with self.assertRaisesRegex(ValueError, "最多加入"):
                library.reading_chapters(book["id"], max_chars=exact_limit - 1)

        self.assertEqual(within_limit, chapters)

    def test_epub_import_reports_chapters_with_undecodable_text(self):
        epub = self._epub_bytes(
            [
                ("chapters/valid.xhtml", "第一章\n河边的风很轻。".encode("utf-8")),
                ("chapters/broken.xhtml", b"\xff"),
            ]
        )
        with TemporaryDirectory(prefix="novel-library-") as directory:
            library = NovelLibrary(Path(directory))

            with self.assertRaisesRegex(ValueError, "chapters/broken.xhtml"):
                library.import_bytes("story.epub", epub)

            self.assertEqual(library.list_books(), [])

    def test_epub_import_reports_missing_spine_resources(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "META-INF/container.xml",
                '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>',
            )
            archive.writestr(
                "OEBPS/content.opf",
                '<package><metadata><title>测试书</title></metadata>'
                '<manifest>'
                '<item id="chapter-1" href="chapters/valid.xhtml" media-type="application/xhtml+xml"/>'
                '<item id="chapter-2" href="chapters/missing.xhtml" media-type="application/xhtml+xml"/>'
                '</manifest>'
                '<spine><itemref idref="chapter-1"/><itemref idref="chapter-2"/></spine>'
                '</package>',
            )
            archive.writestr("OEBPS/chapters/valid.xhtml", "第一章\n正文。".encode("utf-8"))
        with TemporaryDirectory(prefix="novel-library-") as directory:
            library = NovelLibrary(Path(directory))

            with self.assertRaisesRegex(ValueError, "chapters/missing.xhtml"):
                library.import_bytes("story.epub", buffer.getvalue())

            self.assertEqual(library.list_books(), [])


class DecodeTextTests(unittest.TestCase):
    def test_decodes_gb18030_without_bom(self):
        data = "中文小说测试：第一章\n河边的风很轻。".encode("gb18030")
        self.assertEqual(_decode_text(data), "中文小说测试：第一章\n河边的风很轻。")

    def test_decodes_big5_without_bom(self):
        data = "繁體中文小說：第一章\n河邊的風很輕。".encode("big5")
        self.assertEqual(_decode_text(data), "繁體中文小說：第一章\n河邊的風很輕。")

    def test_decodes_utf16_le_with_bom(self):
        data = b"\xff\xfe" + "中文小说测试：第一章\n河边的风很轻。".encode("utf-16-le")
        self.assertEqual(_decode_text(data), "中文小说测试：第一章\n河边的风很轻。")

    def test_decodes_utf16_be_with_bom(self):
        data = b"\xfe\xff" + "中文小说测试：第一章\n河边的风很轻。".encode("utf-16-be")
        self.assertEqual(_decode_text(data), "中文小说测试：第一章\n河边的风很轻。")

    def test_decodes_utf8_without_bom(self):
        data = "中文小说测试：第一章\n河边的风很轻。".encode("utf-8")
        self.assertEqual(_decode_text(data), "中文小说测试：第一章\n河边的风很轻。")

    def test_decodes_utf8_with_bom(self):
        data = b"\xef\xbb\xbf" + "中文小说测试：第一章\n河边的风很轻。".encode("utf-8")
        self.assertEqual(_decode_text(data), "中文小说测试：第一章\n河边的风很轻。")

    def test_decodes_plain_ascii(self):
        self.assertEqual(_decode_text(b"Chapter One\r\nHello.\r\n"), "Chapter One\nHello.")

    def test_empty_data_returns_empty_string(self):
        self.assertEqual(_decode_text(b""), "")

    def test_normalizes_line_endings_and_whitespace(self):
        data = "第一章\r\n  河边的风很轻。\r\n\r\n\r\n她停下脚步。".encode("utf-8")
        self.assertEqual(_decode_text(data), "第一章\n河边的风很轻。\n\n她停下脚步。")

    def test_corrupt_data_raises_value_error(self):
        with self.assertRaisesRegex(ValueError, "无法可靠识别文本编码"):
            _decode_text(b"\xff\xff\xff")

    def test_corrupt_utf16_bom_raises_value_error(self):
        with self.assertRaisesRegex(ValueError, "无法可靠识别文本编码"):
            _decode_text(b"\xff\xfe\x00\xd8")

    def test_utf32_bom_is_not_misdecoded_as_utf16(self):
        for data in (
            b"\xff\xfe\x00\x00" + "中文".encode("utf-32-le"),
            b"\x00\x00\xfe\xff" + "中文".encode("utf-32-be"),
        ):
            with self.assertRaisesRegex(ValueError, "无法可靠识别文本编码"):
                _decode_text(data)
