"""Fake uploads only. Never calls a real provider or external media URL."""
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from board_fixture import png

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("cache_test",ROOT/'scripts/upload_cache.py')
cachemod=importlib.util.module_from_spec(spec);spec.loader.exec_module(cachemod)


class UploadCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='upload-cache-test-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.image=self.root/'image.png';self.image.write_bytes(png(10,20,30))
        self.now=datetime(2026,10,25,tzinfo=timezone.utc);self.calls=[];self.logs=[];self.checks=[]

    def uploader(self, file):
        self.calls.append(str(file))
        return {"data":{"id":"OFFLINE_UPLOAD_"+str(len(self.calls)),"url":"https://media.test/"+str(len(self.calls)),
                        "expires_at":cachemod.iso(self.now+timedelta(hours=1))}}

    def cache(self, service='https://service.test',scope='test-account',probe=None):
        return cachemod.UploadCache(self.root/'cache.json',service,scope,probe=probe or (lambda u:True),clock=lambda:self.now,notify=self.logs.append)

    def test_same_bytes_different_path_reuse_one_upload(self):
        first,receipt=self.cache().resolve(self.image,self.uploader)
        other=self.root/'renamed.png';other.write_bytes(self.image.read_bytes())
        second,reused=self.cache().resolve(other,self.uploader)
        self.assertEqual(first,second);self.assertEqual(len(self.calls),1)
        self.assertEqual(reused['binding_status'],'reused')
        self.assertTrue({'service','scope','sha256','upload_id','reference','expires_at'}.issubset(receipt))

    def test_services_and_accounts_never_share_uploads(self):
        self.cache().resolve(self.image,self.uploader)
        self.cache('https://different.test').resolve(self.image,self.uploader)
        self.cache(scope='different-account').resolve(self.image,self.uploader)
        self.assertEqual(len(self.calls),3)

    def test_simultaneous_identical_uploads_are_serialized(self):
        start=threading.Barrier(2)
        def task():
            start.wait()
            return self.cache().resolve(self.image,self.uploader)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:task(),range(2)))
        self.assertEqual(len(self.calls),1)
        self.assertEqual({r[1]['binding_status'] for r in results},{'uploaded','reused'})

    def test_expired_reference_reports_reason_and_uploads_again(self):
        self.cache().resolve(self.image,self.uploader);self.now+=timedelta(hours=2)
        _,receipt=self.cache().resolve(self.image,self.uploader)
        self.assertEqual(len(self.calls),2);self.assertEqual(receipt['binding_status'],'uploaded')
        self.assertIn('过期',' '.join(self.logs))

    def test_unknown_expiry_is_probed_and_not_invented(self):
        def upload(file):
            self.calls.append(str(file));return {'data':{'url':'https://media.test/no-expiry'}}
        _,receipt=self.cache().resolve(self.image,upload)
        self.assertIsNone(receipt['expires_at']);self.assertIsNone(receipt['upload_id'])
        self.cache(probe=lambda u:self.checks.append(u) or True).resolve(self.image,upload)
        self.assertEqual(len(self.calls),1);self.assertEqual(len(self.checks),1)
        self.cache(probe=lambda u:False).resolve(self.image,upload)
        self.assertEqual(len(self.calls),2);self.assertIn('可用性核验失败',' '.join(self.logs))

    def test_head_rejection_does_not_discard_a_working_get_reference(self):
        class Response:
            status=206
            def __enter__(self):return self
            def __exit__(self,*args):pass
        with patch.object(cachemod.urllib.request,'urlopen',side_effect=[OSError('HEAD unsupported'),Response()]) as request:
            self.assertTrue(cachemod.probe_reference('https://media.test/working'))
            self.assertEqual(request.call_args_list[0].args[0].get_method(),'HEAD')
            self.assertEqual(request.call_args_list[1].args[0].get_method(),'GET')
            self.assertEqual(request.call_args_list[1].args[0].get_header('Range'),'bytes=0-0')

    def test_same_path_changed_bytes_is_a_new_input(self):
        _,first=self.cache().resolve(self.image,self.uploader)
        self.image.write_bytes(png(11,22,33));_,second=self.cache().resolve(self.image,self.uploader)
        self.assertNotEqual(first['sha256'],second['sha256']);self.assertEqual(len(self.calls),2)

    def test_corrupt_records_fail_without_silent_reupload(self):
        (self.root/'cache.json').write_text('{broken',encoding='utf-8')
        with self.assertRaises(ValueError):self.cache().resolve(self.image,self.uploader)
        self.assertEqual(self.calls,[])

    def test_undocumented_or_invalid_expiry_does_not_make_permanent_receipt(self):
        end=cachemod.expiry({'data':{}},'https://media.test/a?Expires=1792886400',self.now)
        self.assertIsNotNone(end)
        self.assertIsNone(cachemod.expiry({'data':{}},'https://media.test/a',self.now))

    def test_image_task_same_filename_new_bytes_cannot_resume_old_job(self):
        try:
            import PIL
        except ImportError:
            self.skipTest('image helper requires Pillow; run with the bundled Python')
        spec=importlib.util.spec_from_file_location('image_helper_test',ROOT/'scripts/toapis_image.py')
        image=importlib.util.module_from_spec(spec);spec.loader.exec_module(image)
        prompt=self.root/'prompt.txt';prompt.write_text('offline test',encoding='utf-8')
        args=SimpleNamespace(prompt_file=str(prompt),size='16:9',resolution='2k',reference=[str(self.image)],
            output=str(self.root/'out.png'),job_file=None,dry_run=False,max_polls=1)
        def api(base,key,method,path,payload=None,multipart=None):
            if multipart:return self.uploader(multipart)
            return {'id':'OFFLINE_FAILED_TASK','status':'failed'}
        with patch.dict(os.environ,{'TOAPIS_UPLOAD_CACHE':str(self.root/'client-cache.json'),'TOAPIS_UPLOAD_SCOPE':'offline-test'}), \
             patch.object(image,'load_api_key',return_value='synthetic-not-a-real-key'),patch.object(image,'api_json',side_effect=api):
            with self.assertRaisesRegex(RuntimeError,'失败'):image.run(args)
            job=json.loads(Path(args.output+'.job.json').read_text(encoding='utf-8'))
            self.assertEqual(job['source_references'][0]['sha256'],cachemod.file_hash(self.image))
            self.image.write_bytes(png(60,70,80))
            with self.assertRaisesRegex(ValueError,'其他参数'):image.run(args)
            self.assertEqual(len(self.calls),1)

    def test_same_job_concurrent_runs_do_not_create_twice(self):
        spec=importlib.util.spec_from_file_location('locked_image_helper',ROOT/'scripts/toapis_image.py')
        image=importlib.util.module_from_spec(spec);spec.loader.exec_module(image)
        prompt=self.root/'prompt.txt';prompt.write_text('offline test',encoding='utf-8')
        args=SimpleNamespace(prompt_file=str(prompt),size='16:9',resolution='2k',reference=[str(self.image)],
            output=str(self.root/'concurrent.png'),job_file=None,dry_run=False,max_polls=1)
        creates=[];start=threading.Barrier(2)
        def api(base,key,method,path,payload=None,multipart=None):
            if multipart:return self.uploader(multipart)
            creates.append(path);time.sleep(.1)
            return {'id':'OFFLINE_FAILED_TASK','status':'failed'}
        def run():
            start.wait()
            try:image.run(args)
            except RuntimeError as error:return str(error)
            self.fail('fake task must fail')
        with patch.dict(os.environ,{'TOAPIS_UPLOAD_CACHE':str(self.root/'cache.json'),'TOAPIS_UPLOAD_SCOPE':'offline'}), \
             patch.object(image,'load_api_key',return_value='synthetic-not-real'),patch.object(image,'api_json',side_effect=api):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:run(),range(2)))
        self.assertEqual(len(creates),1);self.assertEqual(len(self.calls),1)
        self.assertTrue(all('失败' in text for text in results))
