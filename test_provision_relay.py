import base64,struct,unittest
import provision_relay as m
def pub(n):
    return 'ssh-ed25519 '+base64.b64encode(struct.pack('>I',11)+b'ssh-ed25519'+struct.pack('>I',32)+bytes([n])*32).decode()
class Tests(unittest.TestCase):
    def test_config(self):
        c=m.config(2222)
        self.assertIn('ListenAddress 127.0.0.1',m.config(2222,'cloudflare'))
        self.assertIn('ListenAddress 0.0.0.0',c)
        with self.assertRaises(ValueError):m.config(2222,'bad')
        for x in ('GatewayPorts no','PermitRootLogin no','PasswordAuthentication no','MaxSessions 0','AllowTcpForwarding remote','AllowTcpForwarding local','PermitOpen none','PermitListen none'):self.assertIn(x,c)
        self.assertIn('permitlisten="127.0.0.1:23456"',m.device_key(pub(1),23456))
        self.assertIn('permitopen="127.0.0.1:23456"',m.tech_key(pub(2),23456))
    def test_validation(self):
        d={'schema':1,'agent':'a'*32,'relay_client_key':pub(1),'appliance_host_key':pub(2)}
        self.assertEqual(m.validate_prepare(d),d)
        for bad in ({'agent':'../../root'},{'relay_client_key':'command="id" '+pub(1)}):
            with self.assertRaises(ValueError):m.validate_prepare({**d,**bad})
        for h,p in [('relay.example.com',22),('relay.example.com',23456),('-evil',2222)]:
            with self.assertRaises(ValueError):m.host_port(h,p)
