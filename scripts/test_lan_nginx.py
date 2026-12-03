from pathlib import Path
import runpy
import unittest


scripts = Path(__file__).resolve().parent
render = runpy.run_path(str(scripts / "render-lan-nginx.py"))["render"]
template = (scripts.parent / "frontend/nginx.conf").read_text(encoding="utf-8")


class LanNginxTest(unittest.TestCase):
    def test_render_keeps_authoritative_proxy_and_security_headers(self):
        config = render(template, "192.168.20.10", 8443, "192.168.20.0/24")
        self.assertIn("listen 443 ssl;", config)
        self.assertIn("allow 192.168.20.0/24;\n  deny all;", config)
        self.assertIn("proxy_set_header Host 192.168.20.10:8443;", config)
        self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", config)
        self.assertIn('proxy_set_header X-Forwarded-Host "";', config)
        for header in (
            "Strict-Transport-Security", "Content-Security-Policy", "X-Content-Type-Options",
            "X-Frame-Options", "Referrer-Policy", "Permissions-Policy",
        ):
            self.assertEqual(config.count(f"proxy_hide_header {header};"), 1)
        self.assertIn("location = /.well-known/security.txt", config)
        self.assertIn(r"location ~ /\. { return 404; }", config)

    def test_request_logs_keep_only_non_content_metadata(self):
        config = render(template, "127.0.0.1", 8443, "127.0.0.0/8")
        log_format = config.split("map $uri", 1)[0]
        for field in ("$request_id", "$request_method", "$status", "$request_time"):
            self.assertIn(field, log_format)
        for field in ("$remote_addr", "$request_uri", "$http_referer", "$args", "$http_cookie"):
            self.assertNotIn(field, log_format)
        self.assertIn("error_log /dev/null;", config)

    def test_rejects_public_unrelated_and_noncanonical_lan_inputs(self):
        for host, port, lan in (
            ("192.168.20.10", 8443, "0.0.0.0/0"),
            ("192.168.20.10", 8443, "192.168.10.0/24"),
            ("192.168.20.10", 8443, "192.168.20.10/24"),
            ("192.168.20.10", 65536, "192.168.20.0/24"),
            ("2001:db8::1", 8443, "192.168.20.0/24"),
        ):
            with self.subTest(host=host, port=port, lan=lan), self.assertRaises(ValueError):
                render(template, host, port, lan)

    def test_template_drift_fails_closed(self):
        unexpected_template = template.replace("listen 80;", "listen 8080;")
        with self.assertRaisesRegex(ValueError, "Expected one"):
            render(unexpected_template, "127.0.0.1", 8443, "127.0.0.0/8")


if __name__ == "__main__":
    unittest.main()
