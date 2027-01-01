"""Validate candidate syntax in an isolated temporary Nginx configuration."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory(prefix="log-nginx-", dir="/tmp/opencode") as temp:
    work = Path(temp)
    conf = work / "nginx.conf"
    conf.write_text(f"""
pid {work}/nginx.pid;
error_log {work}/error.log;
events {{}}
http {{
  access_log off;
  client_body_temp_path {work}/body;
  proxy_temp_path {work}/proxy;
  fastcgi_temp_path {work}/fastcgi;
  uwsgi_temp_path {work}/uwsgi;
  scgi_temp_path {work}/scgi;
  server {{
    listen 127.0.0.1:18096;
    server_name dapps.faravel.app;
    include {root}/deploy/log.location.conf;
  }}
}}
""")
    subprocess.run(["nginx", "-t", "-p", temp, "-c", str(conf)], check=True)
print("PASS isolated Nginx /log/ candidate syntax (no service reload)")
