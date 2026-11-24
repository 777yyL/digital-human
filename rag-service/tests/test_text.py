import unittest


class TextTests(unittest.TestCase):
    def test_auto_docx_headings_and_table_order(self):
        from io import BytesIO
        from docx import Document
        from app.text import extract, chunks
        doc = Document()
        doc.add_heading('参观须知',1)
        doc.add_table(1,1).cell(0,0).text = '入口登记'
        doc.add_heading('集合地点',1)
        doc.add_paragraph('以指示牌为准')
        buf = BytesIO()
        doc.save(buf)
        pages = extract('guide.docx',buf.getvalue())
        parts = chunks(pages,100,20,'auto')
        self.assertEqual([p['text'].strip() for p in parts],['参观须知\n入口登记','集合地点\n以指示牌为准'])
        self.assertEqual(parts[1]['method'],'heading')

    def test_chunks_preserve_page_and_overlap(self):
        from app.text import chunks
        result = chunks([{'text': 'abcdef' * 40, 'page': 2}], 100, 20, 'fixed')
        self.assertEqual(result[0]['text'][-20:], result[1]['text'][:20])
        self.assertTrue(all(x['page'] == 2 and len(x['text']) <= 100 for x in result))

    def test_rrf_combines_ranks_without_mixing_score_units(self):
        from app.text import fuse
        result = fuse([[{'id': 'a'}, {'id': 'b'}], [{'id': 'b'}, {'id': 'c'}]])
        self.assertEqual(result[0]['id'], 'b')

    def test_utf8_and_empty_documents(self):
        from app.text import extract
        self.assertEqual(extract('a.md', '# 安全'.encode())[0]['text'], '# 安全')
        with self.assertRaises(ValueError):
            extract('empty.txt', b'   ')


if __name__ == '__main__':
    unittest.main()
