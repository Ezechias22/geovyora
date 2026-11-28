"""Publication must preserve owner content and bind all four public versions."""
import html
import importlib.util
import json
import sqlite3
import unittest
from pathlib import Path
import test_workflows as fixtures
from db import one, rows
ROOT=Path(__file__).parent
PACKAGE=json.loads((ROOT/'editorial/news/2026-11-16-haiti-stadium-diaspora.json').read_text())
FINAL={x['article_id']:x['expected'] for x in json.loads((ROOT/'editorial/reporting/2026-11-16-public-wording.json').read_text())}
FINAL.update({x['article_id']:x['expected'] for x in json.loads((ROOT/'editorial/reporting/2026-11-27-deep-review.json').read_text())})

class StadiumNews(fixtures.Fixture):
    def test_news_and_opinion_have_complete_versions_and_distinct_authorship(self):
        for article in PACKAGE:
            record=one('SELECT * FROM articles WHERE id=?',(article['id'],))
            self.assertEqual(record['author'],article['author'])
            self.assertEqual(record['image'],'')
            self.assertEqual(record['sources'],'')
            for locale in ('fr','en','pt-BR','es'):
                data=FINAL.get(article['id'],{}).get(locale,article if locale=='fr' else article['translations'][locale])
                if locale!='fr':
                    tr=one("SELECT data FROM translations WHERE target_type='article' AND target_id=? AND version=? AND locale=?",(article['id'],record['updated_at'],locale))
                    self.assertEqual(json.loads(tr['data'])['body'],data['body'])
                response=self.c.get('/'+locale+'/article/'+article['slug'])
                self.assertEqual(response.status_code,200)
                text=html.unescape(response.text)
                self.assertIn('<h1>'+data['title']+'</h1>',text)
                self.assertIn(data['body'].split('\n\n')[-1],text)
                self.assertNotIn('translation-note',text)
                self.assertNotRegex(text,r'\b(?:AI|IA)\b')
                self.assertIn('/'+locale+'/article/'+article['slug'],self.c.get('/sitemap.xml').text)
                self.assertIn(article['slug'],self.c.get('/'+locale+'/world').text)
    def test_public_pages_do_not_describe_the_publication_as_ai_generated(self):
        from html.parser import HTMLParser
        class VisibleText(HTMLParser):
            def __init__(self):
                super().__init__();self.parts=[]
            def handle_data(self,data):
                self.parts.append(data)
        articles=rows("SELECT slug FROM articles WHERE status='published' AND demo=0")
        for locale in ('fr','en','pt-BR','es'):
            paths=['/'+locale+'/'+page for page in ('','world','about','editorial','contact','submit-news')]
            paths.extend('/'+locale+'/article/'+a['slug'] for a in articles)
            for path in paths:
                with self.subTest(path=path):
                    response=self.c.get(path)
                    self.assertEqual(response.status_code,200)
                    parser=VisibleText();parser.feed(response.text)
                    self.assertNotRegex(' '.join(parser.parts),r'\b(?:AI|IA)\b')

class StadiumMigration(unittest.TestCase):
    def test_repeat_publication_preserves_deleted_article_and_owner_translation(self):
        spec=importlib.util.spec_from_file_location('stadium_news',ROOT/'migrations/030_haiti_stadium_diaspora.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with sqlite3.connect(':memory:') as db:
            db.executescript((ROOT/'migrations/001_initial.sql').read_text())
            db.execute('CREATE TABLE categories(id TEXT PRIMARY KEY,name TEXT UNIQUE,slug TEXT UNIQUE,sort_order INTEGER,active INTEGER)')
            module.apply(db,lambda q:q)
            self.assertEqual(db.execute('SELECT count(*) FROM articles').fetchone()[0],2)
            self.assertEqual(db.execute('SELECT count(*) FROM translations').fetchone()[0],6)
            db.execute("UPDATE articles SET body='Owner revision',status='deleted',image='owner-photo' WHERE id=?",(PACKAGE[0]['id'],))
            db.execute("UPDATE translations SET data=? WHERE target_id=? AND locale='en'",(json.dumps({'body':'Owner translation'}),PACKAGE[0]['id']))
            module.apply(db,lambda q:q)
            self.assertEqual(db.execute('SELECT body,status,image FROM articles WHERE id=?',(PACKAGE[0]['id'],)).fetchone(),('Owner revision','deleted','owner-photo'))
            self.assertEqual(db.execute('SELECT count(*) FROM translations').fetchone()[0],6)
            self.assertEqual(json.loads(db.execute("SELECT data FROM translations WHERE target_id=? AND locale='en'",(PACKAGE[0]['id'],)).fetchone()[0])['body'],'Owner translation')
