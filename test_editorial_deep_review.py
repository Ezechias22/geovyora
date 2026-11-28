"""Reader-value revisions must retain source provenance and current translations."""
import html
import importlib.util
import json
import sqlite3
import unittest
from pathlib import Path
import test_workflows as fixtures
from db import one, rows, write
ROOT=Path(__file__).parent
PACKAGE=json.loads((ROOT/'editorial/reporting/2026-11-27-deep-review.json').read_text())

class DeepReviewPublic(fixtures.Fixture):
    def test_every_revised_article_keeps_its_sources_and_complete_current_versions(self):
        self.assertEqual(len(rows("SELECT id FROM articles WHERE status='published' AND demo=0")),24)
        for change in PACKAGE:
            article=one('SELECT * FROM articles WHERE id=?',(change['article_id'],))
            self.assertEqual(article['body'],change['expected']['fr']['body'])
            for source in change['sources_after'].splitlines():
                self.assertIn(source,article['sources'].splitlines())
            for locale,expected in change['expected'].items():
                with self.subTest(article=article['id'],locale=locale):
                    if locale!='fr':
                        tr=one("SELECT data FROM translations WHERE target_type='article' AND target_id=? AND version=? AND locale=?",(article['id'],article['updated_at'],locale))
                        self.assertIsNotNone(tr)
                        self.assertEqual(json.loads(tr['data'])['body'],expected['body'])
                    response=self.c.get('/'+locale+'/article/'+article['slug'])
                    text=html.unescape(response.text)
                    self.assertEqual(response.status_code,200)
                    self.assertIn('<h1>'+expected['title']+'</h1>',text)
                    self.assertNotIn('translation-note',text)
                    if change['notes']:self.assertIn(change['notes'][locale],text)
    def test_revision_date_is_distinct_from_original_publication_date(self):
        article=one('SELECT * FROM articles WHERE id=?',(PACKAGE[0]['article_id'],))
        try:
            write("UPDATE articles SET publish_at='2026-11-02T00:00:00+00:00' WHERE id=?",(article['id'],))
            for locale,label in [('fr','Mis à jour le'),('en','Updated on'),('pt-BR','Atualizado em'),('es','Actualizado el')]:
                text=html.unescape(self.c.get('/'+locale+'/article/'+article['slug']).text)
                self.assertIn('datetime="2026-11-02T00:00:00+00:00"',text)
                self.assertIn(label,text)
                self.assertIn('datetime="'+article['updated_at']+'"',text)
        finally:
            write('UPDATE articles SET publish_at=? WHERE id=?',(article['publish_at'],article['id']))

class DeepReviewGuard(unittest.TestCase):
    def test_owner_notes_media_dates_and_old_versions_survive_and_missing_translation_blocks_revision(self):
        spec=importlib.util.spec_from_file_location('deep_review',ROOT/'migrations/032_editorial_deep_review.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        change=PACKAGE[0]
        original=dict(change['expected']['fr']);original['sources']=change['sources_after']
        for edit in reversed(change['locales']['fr']):
            original[edit['field']]=original[edit['field']].replace(edit['new'],edit['old'],1)
        translations={}
        for locale in ('en','pt-BR','es'):
            data=dict(change['expected'][locale])
            for edit in reversed(change['locales'][locale]):
                data[edit['field']]=data[edit['field']].replace(edit['new'],edit['old'],1)
            translations[locale]=data
        with sqlite3.connect(':memory:') as db:
            db.executescript((ROOT/'migrations/001_initial.sql').read_text())
            db.execute("INSERT INTO articles(id,slug,title,subtitle,body,category,author,locale,status,image,publish_at,created_at,updated_at,sources) VALUES (?,?,?,?,?,'News','Owner','fr','published','owner-photo','original-publication','old','old',?)",(change['article_id'],change['slug'],original['title'],original['subtitle'],original['body']+'\n\nOwner note.',original['sources']))
            for locale in ('en','es'):
                db.execute("INSERT INTO translations VALUES (?,'article',?,'old',?,?,1,'old')",(locale,change['article_id'],locale,json.dumps(translations[locale])))
            module.apply(db,lambda q:q)
            self.assertEqual(db.execute('SELECT updated_at FROM articles').fetchone()[0],'old')
            db.execute("INSERT INTO translations VALUES ('pt','article',?,'old','pt-BR',?,1,'old')",(change['article_id'],json.dumps(translations['pt-BR'])))
            module.apply(db,lambda q:q)
            row=db.execute('SELECT body,image,publish_at,updated_at FROM articles').fetchone()
            self.assertEqual(row[0],change['expected']['fr']['body']+'\n\nOwner note.')
            self.assertEqual(row[1:3],('owner-photo','original-publication'))
            self.assertNotEqual(row[3],'old')
            self.assertEqual(db.execute('SELECT count(*) FROM translations').fetchone()[0],6)
            self.assertEqual(db.execute('SELECT count(*) FROM revisions').fetchone()[0],1)
            module.apply(db,lambda q:q)
            self.assertEqual(db.execute('SELECT count(*) FROM revisions').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM translations').fetchone()[0],6)
