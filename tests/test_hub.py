import copy
import json
import unittest
import tempfile
from types import SimpleNamespace
from pathlib import Path
from kairos_adapters.manifest import read_json,write_json
from kairos_adapters.hub import make_plan,publish,snapshot_plan

ROOT=Path(__file__).resolve().parents[1]/"registry"
REPO="Walkowicz/kairos-sophron-3.5-4b"
NEXT="1"*40

class MockHub:
    def __init__(self,manifest):
        self.sha=manifest["provenance"]["source_revision"]
        self.private=False
        self.old=None
        self.writes=[]
    def model_info(self,repo):
        return SimpleNamespace(sha=self.sha,private=self.private)
    def read(self,api,repo,sha):
        assert api is self
        assert sha==self.sha
        return self.old
    def upload_file(self,**kwargs):
        assert kwargs["repo_id"]==REPO
        assert kwargs["path_in_repo"]=="kairos.json"
        assert kwargs["parent_commit"]==self.sha
        self.writes.append(kwargs)
        self.old=json.loads(kwargs["path_or_fileobj"])
        self.sha=NEXT
        return SimpleNamespace(oid=NEXT)

class HubTests(unittest.TestCase):
    def setUp(self):
        self.m=read_json(ROOT/"models"/REPO/"kairos.json")
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        write_json(self.root/"models"/REPO/"kairos.json",self.m)
        self.api=MockHub(self.m)

    def plan(self,replace=False):
        return make_plan(self.api,self.root,replace,self.api.read)

    def test_apply_and_verify_only_manifest(self):
        plan=self.plan()
        self.assertEqual(publish(self.api,self.root,plan,False,self.api.read)[0]["status"],"would_create")
        self.assertEqual(self.api.writes,[])
        self.assertEqual(publish(self.api,self.root,plan,True,self.api.read)[0]["status"],"published")
        self.assertEqual(len(self.api.writes),1)
        self.assertEqual(publish(self.api,self.root,plan,True,self.api.read)[0]["status"],"unchanged")
        self.assertEqual(len(self.api.writes),1)

    def test_conflict(self):
        plan=self.plan()
        self.api.sha=NEXT
        self.assertEqual(publish(self.api,self.root,plan,True,self.api.read)[0]["status"],"failed")
        self.assertEqual(self.api.writes,[])

    def test_private_after_plan(self):
        plan=self.plan()
        self.api.private=True
        self.assertEqual(publish(self.api,self.root,plan,True,self.api.read)[0]["status"],"failed")
        self.assertEqual(self.api.writes,[])

    def test_manual_manifest_protected(self):
        self.api.old={"custom":True}
        self.assertEqual(self.plan(True)["actions"][0]["status"],"manual_review")

    def test_managed_replacement_requires_opt_in(self):
        self.api.old=copy.deepcopy(self.m);self.api.old["model_version"]="old"
        self.assertEqual(self.plan()["actions"][0]["status"],"manual_review")
        self.assertEqual(self.plan(True)["actions"][0]["status"],"replace")

    def test_tampered_plan_digest(self):
        plan=self.plan()
        plan["actions"][0]["manifest_sha256"]="f"*64
        with self.assertRaises(ValueError):publish(self.api,self.root,plan,True,self.api.read)
        self.assertEqual(self.api.writes,[])

    def test_duplicate_plan_target(self):
        plan=self.plan()
        plan["actions"].append(copy.deepcopy(plan["actions"][0]))
        with self.assertRaises(ValueError):publish(self.api,self.root,plan,True,self.api.read)
        self.assertEqual(self.api.writes,[])

if __name__=="__main__":unittest.main()
