"""Offline, actual-import controls for capability-only host helpers."""
import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import regional_capability as cap

NAME = "atlas-capability-" + "1" * 32
CID = "2" * 64


def state(**changes):
    return dict(dict(schema=cap.SCHEMA, name=NAME, createState="never-attempted",
                     startState="never-attempted"), **changes)


class CapabilityControls(unittest.TestCase):
    def test_atomic_identity_roundtrip(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "identity.json"
            cap.atomic_identity(target, state())
            self.assertEqual(json.loads(target.read_text()), state())
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertEqual(list(Path(root).iterdir()), [target])

    def test_invalid_identity(self):
        for bad in (dict(state(), name="unrelated"), state(createState="acknowledged"),
                    state(containerId="short"), state(pid=4), state(containerId=CID, pid=4,
                    cgroup="/sys/fs/cgroup/../../tmp/" + CID)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cap.validate_identity(bad)

    def test_inventory_refuses_other_name(self):
        with patch.object(cap, "docker", return_value=(CID + " other\n").encode()):
            with self.assertRaisesRegex(ValueError, "owned_inventory_mismatch"):
                cap.owned_inventory(NAME, time.monotonic() + 5)

    def test_inventory_refuses_duplicate(self):
        row = (CID + " " + NAME + "\n").encode()
        with patch.object(cap, "docker", return_value=row * 2):
            with self.assertRaisesRegex(ValueError, "owned_inventory_ambiguous"):
                cap.owned_inventory(NAME, time.monotonic() + 5)

    def test_inspect_refuses_wrong_label(self):
        with patch.object(cap, "inspect_state", return_value={
                "Name": "/" + NAME, "Config": {"Labels": {cap.LABEL: "other"}}}):
            with self.assertRaisesRegex(ValueError, "owned_identity_mismatch"):
                cap.require_owned(CID, NAME, time.monotonic() + 5)

    def test_empty_inventory_after_uncertain_create_is_incomplete(self):
        with patch.object(cap, "owned_inventory", return_value=[]), patch.object(cap.time, "sleep"):
            result = cap.cleanup_owned(state(createState="uncertain"), time.monotonic() + 10)
        self.assertTrue(result["ownedContainerAbsent"])
        self.assertTrue(result["lateCreateRiskUnresolved"])
        self.assertEqual(result["status"], "incomplete")

    def test_unacknowledged_id_cannot_be_replaced(self):
        known = state(containerId=CID, createState="uncertain")
        with patch.object(cap, "owned_inventory", return_value=["3" * 64]), \
             patch.object(cap, "require_owned") as inspect:
            with self.assertRaisesRegex(ValueError, "cleanup_unexpected_id"):
                cap.cleanup_owned(known, time.monotonic() + 10)
            inspect.assert_not_called()

    def test_never_attempted_is_distinct_from_uncertain(self):
        with patch.object(cap, "owned_inventory", return_value=[]), patch.object(cap.time, "sleep"):
            result = cap.cleanup_owned(state(), time.monotonic() + 10)
        self.assertFalse(result["lateCreateRiskUnresolved"])
        self.assertFalse(result["lateStartRiskUnresolved"])
        self.assertEqual(result["status"], "observed-cleanup")

    def test_unacknowledged_start_stays_incomplete(self):
        journal = state(containerId=CID, createState="acknowledged", startState="uncertain")
        with patch.object(cap, "owned_inventory", return_value=[]), patch.object(cap.time, "sleep"), \
             patch.object(cap, "docker", return_value=b""):
            result = cap.cleanup_owned(journal, time.monotonic() + 10)
        self.assertTrue(result["lateStartRiskUnresolved"])
        self.assertEqual(result["status"], "incomplete")

    def test_cgroup_discovery_failure_does_not_skip_owned_removal(self):
        journal = state(containerId=CID, createState="acknowledged", startState="acknowledged")
        with patch.object(cap, "owned_inventory", side_effect=[[CID], [], [], []]), \
             patch.object(cap.time, "sleep"), \
             patch.object(cap, "require_owned", return_value={"State": {"Running": True, "Pid": 123}}), \
             patch.object(cap, "cgroup", side_effect=PermissionError(13, "denied")), \
             patch.object(cap, "docker", return_value=b"") as docker:
            result = cap.cleanup_owned(journal, time.monotonic() + 10)
        self.assertEqual(docker.call_args_list[0].args[0], ["container", "kill", CID])
        self.assertEqual(docker.call_args_list[1].args[0], ["container", "rm", "--force", CID])
        self.assertEqual(result["errors"][0]["errno"], 13)
        self.assertTrue(result["ownedContainerAbsent"])
        self.assertEqual(result["status"], "incomplete")

    def test_early_exit_before_initial_report_is_not_success(self):
        child = subprocess.Popen([sys.executable, "-c", "pass"], stdout=subprocess.PIPE)
        try:
            with self.assertRaisesRegex(ValueError, "worker_early_exit"):
                cap.bounded_output(child, time.monotonic() + 5, first_line=True)
        finally:
            child.wait(timeout=5)
            child.stdout.close()

    def test_self_proc_identity_matches_group(self):
        observed = cap.proc_identity(os.getpid())
        self.assertEqual(observed["pgid"], os.getpgrp())
        self.assertEqual(observed["session"], os.getsid(0))
        self.assertGreater(observed["startTicks"], 0)


if __name__ == "__main__":
    unittest.main()
