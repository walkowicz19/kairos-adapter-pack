import copy
import tempfile
import unittest
from pathlib import Path
from kairos_adapters.manifest import validate,read_json,compile_manifest,compile_registry,canonical
from kairos_adapters.hub import equivalent,snapshot_plan,publish,manifests
from kairos_adapters.profiles import effective_profile,setup
from kairos_adapters.policy import prepare_request,validate_profile

ROOT=Path(__file__).resolve().parents[1]/"registry"
REPO="Walkowicz/kairos-sophron-3.5-4b"

class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.m=read_json(ROOT/"models"/REPO/"kairos.json")
        self.snapshot=read_json(ROOT/"public-inventory.json")

    def test_all_manifests(self):
        self.assertTrue({e["model"]["id"] for e in self.snapshot} <= {m["repo_id"] for m in manifests(ROOT)})
        for m in manifests(ROOT):
            self.assertNotIn("verified_native",canonical(m))

    def test_public_inventory(self):
        self.assertTrue(all(x["model"]["visibility"]=="public" for x in self.snapshot))

    def test_compilation_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows=compile_registry(self.snapshot,tmp)
            self.assertEqual(len(rows),len(self.snapshot))
            self.assertEqual(canonical(read_json(Path(tmp)/"models"/REPO/"kairos.json")),canonical(self.m))

    def test_schema_major(self):
        m=copy.deepcopy(self.m);m["schema_version"]="2.0.0"
        with self.assertRaises(Exception):validate(m)

    def test_path_traversal(self):
        m=copy.deepcopy(self.m);m["artifacts"][0]["path"]="../evil.gguf"
        with self.assertRaises(ValueError):validate(m)

    def test_no_private(self):
        e=copy.deepcopy(self.snapshot[0]);e["model"]["visibility"]="private"
        with self.assertRaises(ValueError):compile_manifest(e)

    def test_no_incomplete(self):
        e=copy.deepcopy(self.snapshot[0]);e["complete"]=False
        with self.assertRaises(ValueError):compile_manifest(e)

    def test_revision_only_does_not_change_content(self):
        m=copy.deepcopy(self.m);m["provenance"]["source_revision"]="a"*40
        self.assertTrue(equivalent(self.m,m))

    def test_offline_plan(self):
        plan=snapshot_plan(ROOT,self.snapshot)
        self.assertEqual(len(plan["actions"]),len(list(manifests(ROOT))))
        results=publish(None,ROOT,plan)
        for action, result in zip(plan["actions"], results):
            expected="would_"+action["status"] if action["status"] in {"create","replace"} else action["status"]
            self.assertEqual(result["status"],expected)

    def test_classifier_not_chat(self):
        m=read_json(ROOT/"models/Walkowicz/kairos-pi-2.0-low/kairos.json")
        self.assertEqual(effective_profile(m,["chat/completions","responses","embeddings"])["candidate_endpoints"],[])

    def test_setup_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            setup(ROOT,REPO,"pi","http://localhost:8765",tmp,4096)
            with self.assertRaises(FileExistsError):setup(ROOT,REPO,"pi","http://localhost:8765",tmp,4096)

    def test_policy_budget_and_developer_role(self):
        profile={"developer_role_as_system":True,"max_output_tokens":64,"drop_optional_fields":["reasoning_effort"]}
        validate_profile(profile,{"chat/completions"})
        original={"model":REPO,"messages":[{"role":"developer","content":"keep me"}],"reasoning_effort":"high"}
        out=prepare_request(original,"chat/completions",profile)
        self.assertEqual(out["messages"][0],{"role":"system","content":"keep me"})
        self.assertEqual(out["max_tokens"],64)
        self.assertNotIn("reasoning_effort",out)
        self.assertEqual(original["messages"][0]["role"],"developer")

    def test_policy_no_drop_tools(self):
        with self.assertRaises(ValueError):validate_profile({"drop_optional_fields":["tools"]},{"chat/completions"})
        with self.assertRaises(ValueError):prepare_request({"tools":[{"type":"function"}]},"chat/completions",{"allow_tools":False})
        with self.assertRaises(ValueError):prepare_request({"max_tokens":999},"chat/completions",{"max_output_tokens":64})

if __name__=="__main__":unittest.main()
