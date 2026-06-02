import base64
import os
import ssl
import urllib.request
import urllib.parse
import urllib.error
import uno

from ..constants import _with_user_agent, log_to_file

_MIRAI_DIR = os.path.dirname(os.path.dirname(__file__))

import unohelper
try:
    from com.sun.star.awt import MessageBoxButtons as MSG_BUTTONS
    from com.sun.star.awt import XActionListener, XItemListener, XMouseListener, XWindowListener, XTopWindowListener
    from com.sun.star.beans import PropertyValue
    from com.sun.star.container import XNamed
except ImportError:
    class _S1: pass
    class _S2: pass
    class _S3: pass
    class _S4: pass
    class _S5: pass
    class _S6: pass
    MSG_BUTTONS = None
    XActionListener = _S1
    XItemListener = _S2
    XMouseListener = _S3
    XWindowListener = _S4
    XTopWindowListener = _S5
    PropertyValue = _S6
    XNamed = object

class HttpMixin:
    def _secure_http_call(self, method, url, headers=None, body=None, timeout=10, use_proxy=True):
        request = urllib.request.Request(url, data=body, headers=_with_user_agent(headers or {}))
        request.get_method = lambda: str(method or "GET").upper()
        try:
            with self._urlopen(request, context=self.get_ssl_context(), timeout=timeout, use_proxy=use_proxy) as response:
                payload = response.read()
                status = int(getattr(response, "status", 0) or 0)
                response_headers = dict(response.headers.items()) if hasattr(response, "headers") else {}
                return status, response_headers, payload
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read()
            except Exception:
                payload = b""
            response_headers = dict(exc.headers.items()) if hasattr(exc, "headers") and exc.headers else {}
            return int(exc.code), response_headers, payload

    def _relay_headers(self):
        relay_client_id = str(self._get_config_from_file("relay_client_id", "") or "").strip()
        relay_client_key = str(self._get_config_from_file("relay_client_key", "") or "").strip()
        if not relay_client_id or not relay_client_key:
            log_to_file(f"[RELAY] no relay creds: id={'yes' if relay_client_id else 'no'} key={'yes' if relay_client_key else 'no'}")
            return {}
        log_to_file(f"[RELAY] injecting relay headers: id={relay_client_id[:12]}...")
        return {
            "X-Relay-Client": relay_client_id,
            "X-Relay-Key": relay_client_key,
        }
    def _get_proxy_config(self):
        enabled = self._as_bool(self._get_config_from_file("proxy_enabled", False))
        proxy_url = str(self._get_config_from_file("proxy_url", "")).strip()
        username = str(self._get_config_from_file("proxy_username", "")).strip()
        password = str(self._get_config_from_file("proxy_password", ""))
        allow_insecure = self._as_bool(self._get_config_from_file("proxy_allow_insecure_ssl", False))
        return {
            "enabled": enabled,
            "proxy_url": proxy_url,
            "username": username,
            "password": password,
            "allow_insecure_ssl": allow_insecure,
        }

    def _normalize_proxy_url(self, proxy_url):
        proxy_url = (proxy_url or "").strip()
        if not proxy_url:
            return ""
        if "://" not in proxy_url:
            proxy_url = "http://" + proxy_url
        try:
            parsed = urllib.parse.urlparse(proxy_url)
            host = parsed.hostname or ""
            port = parsed.port
            if not host:
                return ""
            if port:
                return f"{parsed.scheme}://{host}:{port}"
            return f"{parsed.scheme}://{host}"
        except Exception:
            return proxy_url

    def _build_proxy_opener(self, proxy_cfg, context=None):
        if not proxy_cfg.get("enabled"):
            log_to_file("[PROXY] disabled")
            handlers = []
            if context is not None:
                handlers.append(urllib.request.HTTPSHandler(context=context))
            return urllib.request.build_opener(*handlers)
        proxy_url = self._normalize_proxy_url(proxy_cfg.get("proxy_url", ""))
        if not proxy_url:
            log_to_file("[PROXY] enabled but proxy_url is empty/invalid")
            handlers = []
            if context is not None:
                handlers.append(urllib.request.HTTPSHandler(context=context))
            return urllib.request.build_opener(*handlers)
        handlers = []
        if context is not None:
            handlers.append(urllib.request.HTTPSHandler(context=context))
        proxy_map = {"http": proxy_url, "https": proxy_url}
        handlers.append(urllib.request.ProxyHandler(proxy_map))
        username = proxy_cfg.get("username", "")
        password = proxy_cfg.get("password", "")
        if username and password:
            try:
                pwd_mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
                pwd_mgr.add_password(None, proxy_url, username, password)
                handlers.append(urllib.request.ProxyBasicAuthHandler(pwd_mgr))
                handlers.append(urllib.request.ProxyDigestAuthHandler(pwd_mgr))
                log_to_file("[PROXY] auth enabled (username+password)")
            except Exception:
                pass
        else:
            log_to_file("[PROXY] auth disabled (empty username or password)")
        try:
            if username and password:
                parsed = urllib.parse.urlparse(proxy_url)
                host = parsed.hostname or ""
                port = f":{parsed.port}" if parsed.port else ""
                proxy_url_auth = f"{parsed.scheme}://{username}:{password}@{host}{port}"
                proxy_map = {"http": proxy_url_auth, "https": proxy_url_auth}
                handlers[-1] = urllib.request.ProxyHandler(proxy_map)
        except Exception:
            pass
        log_to_file(f"[PROXY] using {proxy_url}")
        return urllib.request.build_opener(*handlers)

    def _urlopen(self, request, context=None, timeout=None, use_proxy=True):
        try:
            req_url = str(getattr(request, "full_url", "") or "")
            if "/relay-assistant/" in req_url:
                for header_name, header_value in self._relay_headers().items():
                    try:
                        request.add_header(header_name, header_value)
                    except Exception:
                        pass
        except Exception:
            pass
        proxy_cfg = self._get_proxy_config() if use_proxy else {
            "enabled": False,
            "proxy_url": "",
            "username": "",
            "password": "",
            "allow_insecure_ssl": False,
        }
        allow_insecure = bool(proxy_cfg.get("allow_insecure_ssl"))
        try:
            url = request.full_url if hasattr(request, "full_url") else str(request)
        except Exception:
            url = "<unknown>"
        if proxy_cfg.get("enabled"):
            username = proxy_cfg.get("username", "")
            password = proxy_cfg.get("password", "")
            if username and password:
                try:
                    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
                    if not request.has_header("Proxy-Authorization"):
                        request.add_header("Proxy-Authorization", f"Basic {token}")
                except Exception:
                    pass
        if context is None:
            context = self.get_ssl_context()
        opener = self._build_proxy_opener(proxy_cfg, context=context)
        log_to_file(
            f"[PROXY] request url={url} enabled={proxy_cfg.get('enabled')} "
            f"insecure_ssl={allow_insecure} use_proxy={use_proxy}"
        )
        if timeout is None:
            return opener.open(request)
        return opener.open(request, timeout=timeout)

    def _test_proxy_connection(self, proxy_cfg):
        test_url = "https://example.com"
        try:
            log_to_file(f"[PROXY][TEST] start url={test_url}")
            request = urllib.request.Request(test_url, headers=_with_user_agent({"Accept": "application/json"}))
            context = self.get_ssl_context() if proxy_cfg.get("allow_insecure_ssl") else ssl.create_default_context()
            opener = self._build_proxy_opener(proxy_cfg, context=context)
            log_to_file(f"[PROXY][TEST] connect allow_insecure_ssl={bool(proxy_cfg.get('allow_insecure_ssl'))}")
            with opener.open(request, timeout=8) as response:
                log_to_file(f"[PROXY][TEST] success status={response.status} url={test_url}")
                return True, f"Connexion OK ({response.status}) - URL: {test_url}"
        except Exception as e:
            log_to_file(f"[PROXY][TEST] error url={test_url} err={str(e)}")
            return False, f"Erreur: {str(e)} - URL: {test_url}"

    def _lo_proxy_settings(self):
        settings = {
            "enabled": False,
            "host": "",
            "port": "",
            "username": "",
            "password": "",
            "type": 0,
        }
        try:
            provider = self.ctx.getServiceManager().createInstanceWithContext(
                "com.sun.star.configuration.ConfigurationProvider", self.ctx
            )
            node = PropertyValue()
            node.Name = "nodepath"
            node.Value = "/org.openoffice.Inet/Settings"
            access = provider.createInstanceWithArguments(
                "com.sun.star.configuration.ConfigurationAccess", (node,)
            )
            proxy_type = getattr(access, "ooInetProxyType", 0)
            settings["type"] = int(proxy_type) if proxy_type is not None else 0
            settings["enabled"] = settings["type"] == 1
            http_host = getattr(access, "ooInetProxyHTTPName", "") or ""
            http_port = getattr(access, "ooInetProxyHTTPPort", "") or ""
            https_host = getattr(access, "ooInetProxyHTTPSName", "") or ""
            https_port = getattr(access, "ooInetProxyHTTPSPort", "") or ""
            host = http_host or https_host or ""
            port = http_port or https_port or ""
            settings["host"] = str(host)
            settings["port"] = str(port)
            settings["username"] = str(getattr(access, "ooInetProxyUser", "") or "")
            settings["password"] = str(getattr(access, "ooInetProxyPassword", "") or "")
        except Exception as e:
            log_to_file(f"Failed to read LibreOffice proxy settings: {str(e)}")
        return settings

    def _proxy_mismatch(self):
        cfg = self._get_proxy_config()
        lo = self._lo_proxy_settings()
        mismatches = []
        if cfg["enabled"] != lo["enabled"]:
            mismatches.append("enabled")
        cfg_host = ""
        cfg_port = ""
        if cfg["proxy_url"]:
            normalized = self._normalize_proxy_url(cfg["proxy_url"])
            try:
                parsed = urllib.parse.urlparse(normalized)
                cfg_host = parsed.hostname or ""
                cfg_port = str(parsed.port) if parsed.port else ""
            except Exception:
                pass
        if cfg["enabled"] and lo["enabled"]:
            if cfg_host and lo["host"] and cfg_host != lo["host"]:
                mismatches.append("host")
            if cfg_port and lo["port"] and cfg_port != lo["port"]:
                mismatches.append("port")
            if cfg["username"] and lo["username"] and cfg["username"] != lo["username"]:
                mismatches.append("username")
        return mismatches, cfg, lo
    def get_ssl_context(self):
        """
        Create an SSL context for HTTP calls.
        If available, load the bundled CA chain used by bootstrap endpoints.
        """
        allow_insecure = self._as_bool(self._get_config_from_file("proxy_allow_insecure_ssl", False))
        ssl_context = ssl.create_default_context()
        if allow_insecure:
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE
            return ssl_context

        loaded_bundle = None
        configured_bundle = str(self._get_config_from_file("ca_bundle_path", "") or "").strip()
        candidate_paths = []
        if configured_bundle:
            if configured_bundle.startswith("file://"):
                try:
                    configured_bundle = str(uno.fileUrlToSystemPath(configured_bundle))
                except Exception:
                    pass
            if os.path.isabs(configured_bundle):
                candidate_paths.append(configured_bundle)
            else:
                candidate_paths.append(os.path.join(self._get_user_config_dir(), configured_bundle))
                candidate_paths.append(os.path.join(_MIRAI_DIR, configured_bundle))

        candidate_paths.append(
            os.path.join(
                _MIRAI_DIR,
                "CAbundle",
                "scaleway-bootstrap-ca-chain.pem",
            )
        )

        seen = set()
        for path in candidate_paths:
            candidate = str(path or "").strip()
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            if not os.path.isfile(candidate):
                continue
            try:
                ssl_context.load_verify_locations(cafile=candidate)
                loaded_bundle = candidate
                break
            except Exception as exc:
                self._last_ca_bundle_error = str(exc)

        if loaded_bundle and loaded_bundle != self._last_loaded_ca_bundle:
            self._last_loaded_ca_bundle = loaded_bundle
            self._last_ca_bundle_error = None
            self._last_logged_ca_bundle_error = None
            log_to_file(f"SSL CA bundle loaded: {loaded_bundle}")
        elif not loaded_bundle and self._last_ca_bundle_error:
            if self._last_ca_bundle_error != self._last_logged_ca_bundle_error:
                log_to_file(f"SSL CA bundle load failed: {self._last_ca_bundle_error}")
                self._last_logged_ca_bundle_error = self._last_ca_bundle_error

        return ssl_context
