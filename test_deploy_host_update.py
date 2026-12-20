import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import deploy_host_update as m
import base64,struct

def pub(n):
    return 'ssh-ed25519 '+base64.b64encode(struct.pack('>I',11)+b'ssh-ed25519'+struct.pack('>I',32)+bytes([n])*32).decode()

class Tests(unittest.TestCase):
    def fixture(self):
        a='a'*32
        return dict(schema=1,agent=a,relay='relay.example.com',relay_port=2222,forward_port=23456,relay_user='jbr_'+a[:24],jump_user='jbj_'+a[:24],support_user='jobbi-support',relay_host_key=pub(1),relay_client_key=pub(2),appliance_host_key=pub(3),technician_key=pub(4),transport='cloudflare')
    def test_assignment_scope(self):
        d=self.fixture()
        self.assertEqual(m.assignment(d),d)
        for change in ({'relay':'-oProxyCommand=bad'},{'forward_port':22},{'support_user':'root'},{'transport':'direct'},{'jump_user':'another'}):
            with self.assertRaises(ValueError):m.assignment({**d,**change})
    def test_config_pins_both_keys(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            p=Path(tmp);identity=p/'key';identity.write_text('fixture');identity.chmod(0o600)
            with patch.object(m,'run') as run:
                run.return_value.stdout=pub(4)
                config=m.config_file(self.fixture(),identity,p).read_text()
                self.assertIn('StrictHostKeyChecking yes',config)
                self.assertIn('HostKeyAlias jobbi-support-'+'a'*32,config)
                self.assertIn('ProxyCommand cloudflared access ssh --hostname relay.example.com',config)
                self.assertIn('[relay.example.com]:2222 '+pub(1),(p/'known_hosts').read_text())
                run.return_value.stdout=pub(3)
                with self.assertRaises(ValueError):m.config_file(self.fixture(),identity,p)

    def test_changed_package_stops_before_connecting(self):
        from unittest.mock import Mock
        with patch.object(m, 'copy_package', return_value={'target': 'b'*40}), patch.object(m, 'config_file', new=Mock()) as connect:
            with self.assertRaisesRegex(ValueError, 'changed after review'):
                m.deliver(self.fixture(), Path('/fixture/key'), Path(__file__), Path('/fixture/package'), expected={'target':'a'*40})
            connect.assert_not_called()

    def test_mismatched_installed_revision_stops_before_upload(self):
        import json
        from unittest.mock import Mock
        manifest = {'base':'a'*40, 'target':'b'*40, 'sequence':3}
        state = {'installed':'c'*40, 'phase':'idle', 'sequence':2}
        with patch.object(m,'copy_package',return_value=manifest), patch.object(m,'config_file',return_value=Path('/fixture/config')), patch.object(m,'run',side_effect=[Mock(stdout='0'),Mock(stdout=json.dumps(state))]) as run:
            with self.assertRaisesRegex(ValueError, 'revision or update sequence'):
                m.deliver(self.fixture(), Path('/fixture/key'), Path(__file__), Path('/fixture/package'))
            self.assertEqual(run.call_count,2)

    def test_exact_staged_retry_and_local_guarded_activation(self):
        import json
        from unittest.mock import Mock
        manifest={'base':'a'*40,'target':'b'*40,'sequence':3}
        state={'installed':manifest['base'],'target':manifest['target'],'previous':manifest['base'],'sequence':3,'phase':'staged'}
        with patch.object(m,'copy_package',return_value=manifest),patch.object(m,'config_file',return_value=Path('/fixture/config')) as config,patch.object(m,'run',side_effect=[Mock(stdout='0'),Mock(stdout=json.dumps(state)),Mock()]) as run:
            m.deliver(self.fixture(),Path('/fixture/key'),Path(__file__),Path('/fixture/package'),True,local_relay=True,guarded=True)
            config.assert_called_once()
            self.assertTrue(config.call_args.kwargs['local_relay'])
            self.assertEqual(run.call_count,3)
            self.assertIn('host_update_guard.py activate',run.call_args.args[-1])
    def test_installed_retry_does_not_reboot(self):
        import json
        from unittest.mock import Mock
        manifest={'base':'a'*40,'target':'b'*40,'sequence':3}
        state={'installed':manifest['target'],'target':manifest['target'],'previous':manifest['base'],'sequence':3,'phase':'installed'}
        with patch.object(m,'copy_package',return_value=manifest),patch.object(m,'config_file',return_value=Path('/fixture/config')),patch.object(m,'run',side_effect=[Mock(stdout='0'),Mock(stdout=json.dumps(state))]) as run:
            m.deliver(self.fixture(),Path('/fixture/key'),Path(__file__),Path('/fixture/package'),True,local_relay=True,guarded=True)
            self.assertEqual(run.call_count,2)
