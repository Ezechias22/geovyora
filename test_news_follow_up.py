"""Check the published content and preservation guards of the news follow-up."""
import html
import importlib.util
import json
import unittest
from pathlib import Path
import test_workflows as fixtures
from db import one, rows
ROOT=Path(__file__).parent
PACKAGE=json.loads((ROOT/'editorial/reporting/2026-11-15-follow-up.json').read_text())
FINAL={x['article_id']:x['expected'] for x in json.loads((ROOT/'editorial/reporting/2026-11-27-deep-review.json').read_text())}

class NewsFollowUp(fixtures.Fixture):
    def test_all_four_versions_publish_the_expected_content(self):
        for change in PACKAGE:
            article=one('SELECT * FROM articles WHERE id=?',(change['article_id'],))
            current=FINAL.get(change['article_id'],change['expected'])
            self.assertEqual(article['body'],current['fr']['body'])
            for locale,expected in current.items():
                with self.subTest(article=article['id'],locale=locale):
                    if locale!='fr':
                        tr=one("SELECT data FROM translations WHERE target_type='article' AND target_id=? AND version=? AND locale=?",(article['id'],article['updated_at'],locale))
                        self.assertIsNotNone(tr)
                        self.assertEqual(json.loads(tr['data'])['body'],expected['body'])
                    response=self.c.get('/'+locale+'/article/'+change['slug'])
                    self.assertEqual(response.status_code,200)
                    text=html.unescape(response.text)
                    self.assertIn('<h1>'+expected['title']+'</h1>',text)
                    self.assertNotIn('translation-note',text)
                    if change['notes']:self.assertIn(change['notes'][locale],text)
            for source in change['sources_after'].replace('\\n','\n').splitlines():
                self.assertIn(source,article['sources'].replace('\\n','\n'))
    def test_migration_skips_all_languages_if_one_current_translation_is_missing(self):
        spec=importlib.util.spec_from_file_location('follow_up',ROOT/'migrations/029_news_follow_up.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        import sqlite3
        change=PACKAGE[0]
        with sqlite3.connect(':memory:') as db:
            db.executescript((ROOT/'migrations/001_initial.sql').read_text())
            old=json.loads((ROOT/'editorial/reporting/2026-11-10-content-review.json').read_text())
            original=next(x for x in old if x['article_id']==change['article_id'])
            fr=original['expected']['fr']
            db.execute("INSERT INTO articles(id,slug,title,subtitle,body,category,author,locale,status,image,publish_at,created_at,updated_at,sources) VALUES (?,?,?,?,?,'News','Geovyora','fr','published','photo','date','old','old',?)",(change['article_id'],change['slug'],fr['title'],fr['subtitle'],fr['body'],original['sources_after']))
            for locale in ('en','es'):
                db.execute("INSERT INTO translations VALUES (?,'article',?,'old',?,?,1,'old')",(locale,change['article_id'],locale,json.dumps(original['expected'][locale])))
            before=db.execute('SELECT * FROM articles').fetchall()
            module.apply(db,lambda q:q)
            self.assertEqual(db.execute('SELECT * FROM articles').fetchall(),before)
            self.assertEqual(db.execute('SELECT count(*) FROM revisions').fetchone()[0],0)
