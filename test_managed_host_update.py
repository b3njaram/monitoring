import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import managed_host_update as m
class Tests(unittest.TestCase):
    def test_denied_deploy_never_opens_ssh(self):
        with patch.object(m,'call',side_effect=ValueError('not authorized')),patch.object(m,'deliver') as deliver:
            with self.assertRaisesRegex(ValueError,'not authorized'):m.deploy('fleet','a'*32,Path('/pkg'),Path('/pub'))
            deliver.assert_not_called()
    def test_exact_local_key_and_reservation(self):
        agent='a'*32
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);private=root/'guided-technicians'/agent/'id_ed25519';private.parent.mkdir(parents=True);private.touch()
            assignment={'agent':agent,'technician_key':'key'}
            with patch.object(m.relay,'ROOT',root),patch.object(m,'call',side_effect=[assignment,assignment,True]) as call,patch.object(m.relay,'read_json',return_value=assignment),patch.object(m.relay,'key',return_value='key'),patch.object(m,'technician',return_value=(private,'key')),patch.object(m,'deliver') as deliver:
                m.deploy('fleet',agent,Path('/pkg'),Path('/pub'),True)
                deliver.assert_called_once_with(assignment,private,Path('/pub'),Path('/pkg'),True,local_relay=True,guarded=True)
                self.assertEqual(call.call_args.args[2]['result'],'completed')
