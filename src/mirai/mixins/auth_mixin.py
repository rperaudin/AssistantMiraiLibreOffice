import base64
import hashlib
import json
import os
import threading
import time
import urllib.request
import urllib.parse
import uuid
import webbrowser
import uno

from ..constants import _UI, _with_user_agent, log_to_file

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

class AuthMixin:
    def _jwt_payload(self, token):
        try:
            parts = token.split(".")
            if len(parts) < 2:
                return {}
            payload = parts[1]
            padding = "=" * (-len(payload) % 4)
            decoded = base64.urlsafe_b64decode(payload + padding).decode("utf-8")
            return json.loads(decoded)
        except Exception:
            return {}

    def _token_is_expired(self, token, skew_seconds=60):
        payload = self._jwt_payload(token)
        exp = payload.get("exp")
        if not isinstance(exp, (int, float)):
            return False
        return time.time() >= (exp - skew_seconds)
    def _keycloak_config(self, config_data):
        if not isinstance(config_data, dict):
            return {}

        def _flat_keycloak(source):
            if not isinstance(source, dict):
                return None
            flat = {
                "issuerUrl": (
                    source.get("keycloakIssuerUrl")
                    or source.get("issuerUrl")
                    or source.get("issuerURL")
                    or source.get("issuer_url")
                    or source.get("keycloak_base_url")
                    or source.get("issuer")
                ),
                "realm": (
                    source.get("keycloakRealm")
                    or source.get("keycloak_realm")
                    or source.get("realm")
                ),
                "clientId": (
                    source.get("keycloakClientId")
                    or source.get("keycloak_client_id")
                    or source.get("clientId")
                    or source.get("client_id")
                ),
                "clientSecret": (
                    source.get("keycloak_client_secret")
                    or source.get("clientSecret")
                    or source.get("client_secret")
                ),
                "authorization_endpoint": (
                    source.get("authorization_endpoint")
                    or source.get("authorizationEndpoint")
                    or source.get("keycloakAuthorizationEndpoint")
                    or source.get("keycloak_authorization_endpoint")
                    or source.get("auth_endpoint")
                    or source.get("authEndpoint")
                    or source.get("auth_url")
                    or source.get("authUrl")
                    or source.get("auth")
                ),
                "token_endpoint": (
                    source.get("token_endpoint")
                    or source.get("tokenEndpoint")
                    or source.get("keycloakTokenEndpoint")
                    or source.get("keycloak_token_endpoint")
                    or source.get("token_url")
                    or source.get("tokenUrl")
                    or source.get("token")
                ),
                "userinfo_endpoint": (
                    source.get("userinfo_endpoint")
                    or source.get("userinfoEndpoint")
                    or source.get("keycloakUserinfoEndpoint")
                    or source.get("keycloak_userinfo_endpoint")
                    or source.get("user_info_endpoint")
                    or source.get("userInfoEndpoint")
                    or source.get("userinfo")
                ),
            }
            if any(v is not None and str(v).strip() for v in flat.values()):
                return flat
            return None

        settings = self._select_settings(config_data)
        if isinstance(settings, dict):
            if isinstance(settings.get("keycloak"), dict):
                return settings.get("keycloak")
            settings_endpoints = settings.get("endpoints", {})
            if isinstance(settings_endpoints, dict) and isinstance(settings_endpoints.get("keycloak"), dict):
                return settings_endpoints.get("keycloak")
            flat_settings = _flat_keycloak(settings)
            if flat_settings:
                return flat_settings

        endpoints = config_data.get("endpoints", {})
        if not isinstance(endpoints, dict):
            endpoints = {}
        keycloak = config_data.get("keycloak") or endpoints.get("keycloak") or {}
        if isinstance(keycloak, dict):
            return keycloak

        flat_top_level = _flat_keycloak(config_data)
        if flat_top_level:
            return flat_top_level
        return {}

    def _keycloak_endpoint(self, keycloak_config, *names):
        for name in names:
            value = keycloak_config.get(name)
            if value:
                return value
        return ""

    def _normalize_keycloak_realm_base(self, base_url, realm):
        base_url = (base_url or "").strip()
        if not base_url:
            return ""
        base = base_url.rstrip("/")
        if "/realms/" in base:
            return base
        if realm:
            realm_value = str(realm).strip().strip("/")
            if realm_value:
                return f"{base}/realms/{realm_value}"
        return base

    def _keycloak_endpoints(self, config_data):
        keycloak = self._keycloak_config(config_data)

        # â”€â”€ Auth endpoint: always from keycloakIssuerUrl + realm â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        # The PKCE authorization step opens the browser â€” it must navigate
        # to the real Keycloak SSO, never to the relay proxy.
        auth_endpoint = ""
        base_url = (
            self._get_config_from_file("keycloakIssuerUrl", "")
            or self._get_config_from_file("keycloak_base_url", "")
        )
        realm = (
            self._get_config_from_file("keycloakRealm", "")
            or self._get_config_from_file("keycloak_realm", "")
        )
        realm_base = self._normalize_keycloak_realm_base(base_url, realm)
        if realm_base:
            auth_endpoint = f"{realm_base}/protocol/openid-connect/auth"

        # â”€â”€ Token endpoint: prefer explicit (may point to relay) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        # Token exchange and refresh are programmatic HTTP calls from the
        # plugin â€” they can go through the relay proxy when configured.
        token_endpoint = self._keycloak_endpoint(
            keycloak,
            "token_endpoint",
            "tokenEndpoint",
            "token_url",
            "tokenUrl",
            "token"
        )
        if not token_endpoint:
            token_endpoint = (
                self._get_config_from_file("keycloakTokenEndpoint", "")
                or self._get_config_from_file("keycloak_token_endpoint", "")
                or self._get_config_from_file("token_endpoint", "")
                or self._get_config_from_file("tokenEndpoint", "")
            )
        if not token_endpoint and realm_base:
            token_endpoint = f"{realm_base}/protocol/openid-connect/token"

        return auth_endpoint, token_endpoint

    def _request_token(self, token_endpoint, data):
        if not token_endpoint:
            return None
        try:
            log_to_file(
                "Keycloak token request: "
                f"url={token_endpoint} "
                f"grant_type={data.get('grant_type','')} "
                f"client_id={data.get('client_id','')} "
                f"redirect_uri={data.get('redirect_uri','')}"
            )
            encoded = urllib.parse.urlencode(data).encode("utf-8")

            # WAF-safe mode: if token_endpoint is the /auth/token proxy,
            # wrap the form payload in a JSON envelope with base64 encoding.
            # This avoids the WAF blocking POST to URLs containing
            # /openid-connect/token.
            if token_endpoint.rstrip("/").endswith("/auth/token"):
                envelope = json.dumps({
                    "p": base64.b64encode(encoded).decode("ascii")
                }).encode("utf-8")
                request = urllib.request.Request(
                    token_endpoint,
                    data=envelope,
                    headers=_with_user_agent({"Content-Type": "application/json"})
                )
                log_to_file("Using WAF-safe /auth/token envelope")
            else:
                request = urllib.request.Request(
                    token_endpoint,
                    data=encoded,
                    headers=_with_user_agent({"Content-Type": "application/x-www-form-urlencoded"})
                )

            with self._urlopen(request, context=self.get_ssl_context(), timeout=20) as response:
                payload = response.read().decode("utf-8")
            return json.loads(payload)
        except Exception as e:
            log_to_file(f"Token request failed: {str(e)}")
            return None

    def _store_tokens(self, token_response):
        if not isinstance(token_response, dict):
            return
        access_token = token_response.get("access_token", "")
        refresh_token = token_response.get("refresh_token", "")
        if access_token:
            self.set_config("access_token", access_token)
        if refresh_token:
            self.set_config("refresh_token", refresh_token)
        expires_in = token_response.get("expires_in")
        if isinstance(expires_in, (int, float)):
            self.set_config("access_token_expires_at", int(time.time() + int(expires_in)))

    def _clear_tokens(self):
        try:
            self.set_config("access_token", "")
            self.set_config("refresh_token", "")
            self.set_config("access_token_expires_at", 0)
            log_to_file("Keycloak tokens cleared")
        except Exception:
            pass

    def _token_email(self, access_token, userinfo_endpoint=None, allow_network=True):
        payload = self._jwt_payload(access_token)
        email = payload.get("email") or payload.get("preferred_username")
        verified = payload.get("email_verified", payload.get("emailVerified"))
        if email and (verified is None or verified is True):
            return email
        if userinfo_endpoint and allow_network:
            try:
                request = urllib.request.Request(
                    userinfo_endpoint,
                    headers=_with_user_agent({"Authorization": f"Bearer {access_token}"})
                )
                with self._urlopen(request, context=self.get_ssl_context(), timeout=10) as response:
                    payload = response.read().decode("utf-8")
                info = json.loads(payload)
                email = info.get("email") or info.get("preferred_username")
                verified = info.get("email_verified", info.get("emailVerified"))
                if email and (verified is None or verified is True):
                    return email
            except Exception as e:
                log_to_file(f"Userinfo request failed: {str(e)}")
        return None

    def _pkce_code_verifier(self):
        # RFC 7636 recommends 32-96 bytes of entropy; 96 bytes â†’ 128-char base64url verifier
        raw = base64.urlsafe_b64encode(os.urandom(96)).decode("utf-8")
        return raw.rstrip("=")

    def _pkce_code_challenge(self, verifier):
        digest = hashlib.sha256(verifier.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest).decode("utf-8").rstrip("=")

    def _wait_for_auth_code(self, redirect_uri, timeout_seconds=120, tick=None, cancel_event=None):
        try:
            parsed = urllib.parse.urlparse(redirect_uri)
            if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1"):
                return None, "redirect_uri_invalid"
            host = parsed.hostname
            port = parsed.port or 80
            path = parsed.path or "/"
        except Exception:
            return None, "redirect_uri_invalid"

        if cancel_event is None:
            cancel_event = threading.Event()

        done_event = threading.Event()
        result = {"code": None, "error": None}

        from http.server import BaseHTTPRequestHandler, HTTPServer
        try:
            from http.server import ThreadingHTTPServer as CallbackHTTPServer
        except Exception:
            CallbackHTTPServer = HTTPServer

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_GET(self):
                parsed_path = urllib.parse.urlparse(self.path)
                request_path = parsed_path.path or "/"
                expected_path = path or "/"
                log_to_file(f"PKCE callback received: path={request_path} query={parsed_path.query}")
                if request_path.rstrip("/") != expected_path.rstrip("/"):
                    self.send_response(404)
                    self.end_headers()
                    return
                params = urllib.parse.parse_qs(parsed_path.query)
                code = params.get("code", [None])[0]
                error = params.get("error", [None])[0]
                log_to_file(f"PKCE callback parsed: code={'set' if code else 'none'} error={error or 'none'}")
                result["code"] = code
                result["error"] = error
                if code or error:
                    done_event.set()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                html = """<!doctype html>
<html lang="fr">
  <head>
    <meta charset="utf-8"/>
    <title>Authentification terminÃ©e</title>
    <style>
      body { font-family: Arial, sans-serif; margin: 28px; color: #222; background: #f7f8fb; }
      .card { background: #fff; border: 1px solid #e3e6ef; border-radius: 10px; padding: 18px 20px; max-width: 560px; box-shadow: 0 2px 10px rgba(0,0,0,0.04); }
      .muted { color: #666; }
      .ok { display: inline-block; margin-top: 6px; padding: 6px 10px; background: #e8f5e9; color: #1b5e20; border-radius: 6px; font-weight: 600; }
      .small { font-size: 12px; color: #778; margin-top: 10px; }
    </style>
  </head>
  <body>
    <div class="card">
      <h2>Authentification terminÃ©e</h2>
      <div class="ok">Connexion validÃ©e</div>
      <p>Vous pouvez fermer cet onglet et revenir Ã  LibreOffice.</p>
      <p class="muted">Si LibreOffice ne rÃ©agit pas, attendez quelques secondes puis relancez lâ€™action.</p>
      <div class="small">Aucune action supplÃ©mentaire nâ€™est requise ici.</div>
    </div>
  </body>
</html>
"""
                self.wfile.write(html.encode("utf-8"))

        bind_host = "" if host in ("localhost", "127.0.0.1") else host
        try:
            httpd = CallbackHTTPServer((bind_host, port), Handler)
            if hasattr(httpd, "daemon_threads"):
                httpd.daemon_threads = True
        except Exception as e:
            log_to_file(f"Failed to start local callback server: {str(e)}")
            return None, "callback_server_error"
        log_to_file(f"Local callback server listening on http://{bind_host or '0.0.0.0'}:{port}{path}")

        server_thread = threading.Thread(
            target=httpd.serve_forever,
            kwargs={"poll_interval": 0.1},
            daemon=True
        )
        server_thread.start()

        start = time.time()
        try:
            while (
                time.time() - start < timeout_seconds
                and not done_event.is_set()
                and not cancel_event.is_set()
            ):
                if tick:
                    try:
                        tick()
                    except Exception:
                        pass
                time.sleep(0.1)
        finally:
            try:
                httpd.shutdown()
            except Exception:
                pass
            httpd.server_close()
            if server_thread.is_alive():
                try:
                    server_thread.join(timeout=1)
                except Exception:
                    pass

        if cancel_event.is_set() and not result["code"] and not result["error"]:
            return None, "cancelled_by_user"
        if result["error"]:
            return None, result["error"]
        if not result["code"]:
            return None, "timeout"
        return result["code"], None

    def _validate_redirect_uri(self, redirect_uri):
        try:
            parsed = urllib.parse.urlparse(redirect_uri)
            if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1"):
                return redirect_uri
            host = parsed.hostname
            port = parsed.port or 80
            path = parsed.path or "/"
        except Exception:
            return redirect_uri
        return f"http://{host}:{port}{path}"

    def _select_redirect_uri(self, config_data=None):
        redirect_uri = self._get_config_from_file("keycloak_redirect_uri", "")
        if not redirect_uri and isinstance(config_data, dict):
            inner = config_data.get("config", {}) if isinstance(config_data.get("config"), dict) else config_data
            redirect_uri = (
                inner.get("keycloak_redirect_uri")
                or inner.get("redirect_uri")
                or inner.get("redirectUri")
                or ""
            )
            if redirect_uri:
                log_to_file(f"redirect_uri resolved from DM config_data: {redirect_uri}")
        if not redirect_uri:
            return None
        allowed = self._get_config_from_file("keycloak_allowed_redirect_uri", [])
        if not allowed and isinstance(config_data, dict):
            inner = config_data.get("config", {}) if isinstance(config_data.get("config"), dict) else config_data
            allowed = (
                inner.get("keycloak_allowed_redirect_uri")
                or inner.get("allowed_redirect_uri")
                or inner.get("allowedRedirectUri")
                or []
            )
        if isinstance(allowed, str):
            allowed = [u.strip() for u in allowed.split(",") if u.strip()]
        if isinstance(allowed, list) and allowed:
            if redirect_uri not in allowed:
                self._show_message(
                    "Configuration Keycloak invalide",
                    "redirect_uri n'est pas autorisÃ©.\n\n"
                    "VÃ©rifiez keycloak_allowed_redirect_uri."
                )
                return None
        valid = self._validate_redirect_uri(redirect_uri)
        if valid:
            log_to_file(f"Keycloak redirect_uri selected: {valid}")
        return valid

    def _authorization_code_flow(self, config_data):
        auth_endpoint, token_endpoint = self._keycloak_endpoints(config_data)
        if not auth_endpoint or not token_endpoint:
            log_to_file("Keycloak auth endpoints missing; cannot open browser")
            self._show_message(
                "Configuration Keycloak incomplÃ¨te",
                "Impossible d'ouvrir la page d'authentification : endpoints Keycloak manquants.\n\n"
                "VÃ©rifiez keycloakIssuerUrl / keycloakRealm."
            )
            return None

        client_id = self._get_config_from_file("keycloakClientId", "")
        if not client_id:
            log_to_file("Keycloak client_id missing; cannot open browser")
            self._show_message(
                "Configuration Keycloak incomplÃ¨te",
                "Impossible d'ouvrir la page d'authentification : client_id manquant."
            )
            return None

        redirect_uri = self._select_redirect_uri(config_data)
        if not redirect_uri:
            log_to_file("Keycloak redirect_uri missing; cannot open browser")
            self._show_message(
                "Configuration Keycloak incomplÃ¨te",
                "Impossible d'ouvrir la page d'authentification : redirect_uri manquant.\n\n"
                "Exemple : http://localhost:28443/callback"
            )
            return None

        is_first_enrollment = not self._as_bool(self._get_config_from_file("enrolled", False))
        wiz_dialog = wiz_toolkit = wiz_update = wiz_state = None
        if is_first_enrollment:
            proceed, wiz_dialog, wiz_toolkit, wiz_update, wiz_state = self._show_enrollment_wizard()
        else:
            proceed = self._confirm_message(
                "Connexion MIrAI requise",
                "Vous allez Ãªtre redirigÃ© vers la page de connexion MIrAI dans votre navigateur.\n\n"
                "AprÃ¨s la connexion, revenez Ã  LibreOffice.\n\n"
                "Voulez-vous continuer ?"
            )
        if not proceed:
            log_to_file("Keycloak auth canceled by user before browser open")
            return None

        code_verifier = self._pkce_code_verifier()
        code_challenge = self._pkce_code_challenge(code_verifier)
        state = uuid.uuid4().hex

        query = urllib.parse.urlencode({
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state
        })
        auth_url = f"{auth_endpoint}?{query}"
        log_to_file(
            "Keycloak auth URL built: "
            f"auth_endpoint={auth_endpoint} client_id={client_id} redirect_uri={redirect_uri} "
            f"code_challenge={code_challenge} state={state} url={auth_url}"
        )
        try:
            import webbrowser
            webbrowser.open(auth_url)
        except Exception:
            try:
                from com.sun.star.system import XSystemShellExecute
                shell = self.ctx.getServiceManager().createInstanceWithContext(
                    "com.sun.star.system.SystemShellExecute", self.ctx
                )
                if isinstance(shell, XSystemShellExecute):
                    shell.execute(auth_url, "", 0)
            except Exception as e:
                log_to_file(f"Failed to open browser: {str(e)}")

        auth_cancel_event = threading.Event()

        # â”€â”€ Ã‰tape 4/5 : attente du callback Keycloak â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        # Si le wizard est actif, on l'utilise comme dialog d'attente.
        # Sinon on crÃ©e un dialog sÃ©parÃ© (fallback re-login).
        wait_dialog = None

        if wiz_dialog and wiz_update and wiz_toolkit:
            wiz_update(
                "Connexion en cours...",
                "Votre navigateur est ouvert sur la page de connexion.\n\n"
                "Connectez-vous puis revenez dans LibreOffice.",
                "Ã‰tape 4/5 â€” Connexion",
                4,
                btn_cancel="Annuler",
            )

            class _WizAuthCancelListener(unohelper.Base, XActionListener):
                def actionPerformed(self, event):
                    auth_cancel_event.set()
                def disposing(self, event):
                    return

            try:
                wiz_dialog.getControl("wiz_btn_cancel").addActionListener(
                    _WizAuthCancelListener()
                )
            except Exception:
                pass

            tick_state = {"i": 0}

            def _tick():
                tick_state["i"] += 1
                dots = "." * ((tick_state["i"] % 3) + 1)
                try:
                    wiz_dialog.getControl("wiz_text").getModel().Label = (
                        f"En attente de la connexion{dots}\n\n"
                        "Connectez-vous dans le navigateur puis revenez."
                    )
                    wiz_toolkit.processEventsToIdle()
                except Exception:
                    pass

        else:
            # Fallback : dialog sÃ©parÃ© (re-login sans wizard)
            def _show_auth_wait_dialog():
                try:
                    from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
                    ctx = uno.getComponentContext()
                    create = ctx.getServiceManager().createInstanceWithContext
                    dlg = create("com.sun.star.awt.UnoControlDialog")
                    dlg_model = create("com.sun.star.awt.UnoControlDialogModel")
                    dlg.setModel(dlg_model)
                    dlg.setVisible(False)
                    dlg.setTitle("")
                    dlg.setPosSize(0, 0, 300, 120, SIZE)
                    lbl_m = dlg_model.createInstance("com.sun.star.awt.UnoControlFixedTextModel")
                    dlg_model.insertByName("auth_wait_label", lbl_m)
                    lbl_m.Label = "Authentification Keycloak..."
                    lbl_m.NoLabel = True
                    lbl = dlg.getControl("auth_wait_label")
                    lbl.setPosSize(10, 24, 280, 20, POSSIZE)
                    btn_m = dlg_model.createInstance("com.sun.star.awt.UnoControlButtonModel")
                    dlg_model.insertByName("auth_wait_cancel", btn_m)
                    btn_m.Label = "Annuler"
                    btn = dlg.getControl("auth_wait_cancel")
                    btn.setPosSize(100, 72, 100, 26, POSSIZE)
                    frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
                    window = frame.getContainerWindow() if frame else None
                    tk = create("com.sun.star.awt.Toolkit")
                    dlg.createPeer(tk, window)
                    if window:
                        ps = window.getPosSize()
                        dlg.setPosSize(ps.Width / 2 - 150, ps.Height / 2 - 60, 0, 0, POS)
                    dlg.setVisible(True)
                    return dlg, lbl, btn, tk
                except Exception:
                    return None, None, None, None

            class CancelAuthListener(unohelper.Base, XActionListener):
                def actionPerformed(self, event):
                    auth_cancel_event.set()
                def disposing(self, event):
                    return

            wait_dialog, wait_label, wait_cancel_btn, wait_toolkit = _show_auth_wait_dialog()
            if wait_cancel_btn:
                try:
                    wait_cancel_btn.addActionListener(CancelAuthListener())
                except Exception:
                    pass
            tick_state = {"i": 0}

            def _tick():
                if not wait_label or not wait_toolkit:
                    return
                tick_state["i"] += 1
                dots = "." * ((tick_state["i"] % 3) + 1)
                try:
                    if auth_cancel_event.is_set():
                        wait_label.getModel().Label = "Annulation..."
                    else:
                        wait_label.getModel().Label = f"Authentification Keycloak{dots}"
                    wait_toolkit.processEventsToIdle()
                except Exception:
                    pass

        auth_timeout_seconds = 180
        try:
            auth_timeout_seconds = int(self._get_config_from_file("keycloak_auth_timeout_seconds", 180))
        except Exception:
            auth_timeout_seconds = 180
        if auth_timeout_seconds < 60:
            auth_timeout_seconds = 60

        code, error = self._wait_for_auth_code(
            redirect_uri,
            timeout_seconds=auth_timeout_seconds,
            tick=_tick,
            cancel_event=auth_cancel_event
        )

        if wait_dialog:
            try:
                wait_dialog.setVisible(False)
                wait_dialog.dispose()
            except Exception:
                pass

        def _wiz_dispose():
            try:
                wiz_dialog.setVisible(False)
                wiz_dialog.dispose()
            except Exception:
                pass

        def _wiz_show_error_and_wait(title, text, step_label="Ã‰tape 4/5 â€” Connexion"):
            """Affiche une erreur dans le wizard, attend Fermer, ferme le dialog."""
            if not wiz_dialog or not wiz_update or not wiz_toolkit:
                return
            wiz_update(title, text, step_label, 4, btn_next="Fermer")
            wiz_state["cancelled"] = False
            step_snap = wiz_state["step"]
            while wiz_state["step"] == step_snap:
                try:
                    wiz_toolkit.processEventsToIdle()
                except Exception:
                    pass
                time.sleep(0.1)
            _wiz_dispose()

        if error == "cancelled_by_user":
            log_to_file("Authorization code flow cancelled by user")
            _wiz_show_error_and_wait(
                "Connexion annulÃ©e",
                "L'authentification a Ã©tÃ© annulÃ©e.\n\nVous pouvez rÃ©essayer via le menu MIrAI.",
            )
            return None
        if not code:
            log_to_file(f"Authorization code flow failed: {error}")
            if wiz_dialog:
                err_txt = (
                    "DÃ©lai dÃ©passÃ©. VÃ©rifiez la redirection et rÃ©essayez."
                    if error == "timeout"
                    else f"Erreur : {error or 'inconnue'}. VÃ©rifiez la configuration."
                )
                _wiz_show_error_and_wait("Connexion Ã©chouÃ©e", err_txt)
            elif error == "timeout":
                self._show_message(
                    "Connexion expirÃ©e",
                    "Le login Keycloak a expirÃ© avant le retour navigateur.\n\n"
                    f"Redirection attendue:\n{redirect_uri}\n\n"
                    "VÃ©rifiez la redirection et relancez Login."
                )
            return None
        log_to_file("Authorization code received, exchanging for token")

        token_payload = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": code_verifier
        }
        token_response = self._request_token(token_endpoint, token_payload)
        if isinstance(token_response, dict) and token_response.get("access_token"):
            self._store_tokens(token_response)
            access_token = token_response.get("access_token")
            try:
                self._secure_bind_identity(access_token)
            except Exception as exc:
                log_to_file(f"Post-SSO identity bind failed: {str(exc)}")
            try:
                if wiz_dialog and wiz_update and wiz_toolkit and wiz_state:
                    # â”€â”€ Ã‰tape 5/5 : enrÃ´lement dans le wizard â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    wiz_update(
                        "EnrÃ´lement en cours...",
                        "Enregistrement de votre poste auprÃ¨s du service MIrAI...",
                        "Ã‰tape 5/5 â€” EnrÃ´lement",
                        5,
                    )
                    enroll_result = {"done": False, "success": False, "error": ""}

                    def _enroll_worker():
                        try:
                            self._ensure_device_management_state()
                            enroll_result["success"] = self._as_bool(
                                self._get_config_from_file("enrolled", False)
                            )
                            if not enroll_result["success"]:
                                enroll_result["error"] = "Non confirmÃ© par le serveur"
                        except Exception as exc:
                            enroll_result["success"] = False
                            enroll_result["error"] = str(exc)
                        finally:
                            enroll_result["done"] = True

                    threading.Thread(target=_enroll_worker, daemon=True).start()

                    tick_i = [0]
                    while not enroll_result["done"]:
                        tick_i[0] += 1
                        dots = "." * ((tick_i[0] % 3) + 1)
                        try:
                            wiz_dialog.getControl("wiz_text").getModel().Label = (
                                f"Enregistrement en cours{dots}"
                            )
                            wiz_toolkit.processEventsToIdle()
                        except Exception:
                            pass
                        time.sleep(0.4)

                    # â”€â”€ RÃ©sultat â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
                    wiz_state["cancelled"] = False
                    step_snap = wiz_state["step"]
                    if enroll_result["success"]:
                        wiz_update(
                            "EnrÃ´lement terminÃ© !",
                            "L'IA est intÃ©grÃ©e directement dans vos documents\n"
                            "Writer et Calc, accessible depuis le menu MIrAI.\n\n"
                            "Writer :\n"
                            "  â€¢ Ã‰tendre â€” prolonger votre texte avec l'IA\n"
                            "  â€¢ Modifier â€” reformuler ou corriger une sÃ©lection\n"
                            "  â€¢ RÃ©sumer â€” condenser un passage\n"
                            "  â€¢ Simplifier â€” rendre un texte plus accessible\n\n"
                            "Calc :\n"
                            "  â€¢ Transformer â€” appliquer une consigne Ã  chaque cellule\n"
                            "  â€¢ Formule IA â€” gÃ©nÃ©rer une formule par description\n"
                            "  â€¢ Analyser â€” obtenir une synthÃ¨se de vos donnÃ©es\n"
                            "  â€¢ =PROMPT() â€” interroger l'IA dans une cellule\n\n\n"
                            "       Menu MIrAI â†’ ðŸ“š Documentation pour en savoir plus.",
                            "Ã‰tape 5/5 â€” TerminÃ©",
                            5,
                            btn_next="ðŸš€ Commencer Ã  utiliser",
                            title_color=_UI["success"],
                        )
                    else:
                        error_msg = enroll_result["error"] or "Erreur inconnue"
                        wiz_update(
                            "EnrÃ´lement Ã©chouÃ©",
                            f"L'enrÃ´lement a Ã©chouÃ©.\n"
                            f"Raison : {error_msg}\n\n"
                            "Consultez le menu MIrAI â†’ ðŸ“š Documentation\n"
                            "pour obtenir de l'aide.",
                            "Ã‰tape 5/5 â€” Erreur",
                            5,
                            btn_next="Fermer",
                            title_color=_UI["error"],
                        )

                    while wiz_state["step"] == step_snap:
                        try:
                            wiz_toolkit.processEventsToIdle()
                        except Exception:
                            pass
                        time.sleep(0.1)

                    _wiz_dispose()

                else:
                    self._ensure_device_management_state_async()
            except Exception as exc:
                log_to_file(f"Post-SSO enroll scheduling failed: {str(exc)}")
            return access_token
        return None

    def _ensure_access_token(self, config_data, interactive=True):
        access_token = str(self._get_config_from_file("access_token", "")).strip()
        if access_token and not self._token_is_expired(access_token):
            return access_token

        refresh_token = str(self._get_config_from_file("refresh_token", "")).strip()
        keycloak = self._keycloak_config(config_data)
        _, token_endpoint = self._keycloak_endpoints(config_data)
        client_id = (
            keycloak.get("client_id")
            or keycloak.get("clientId")
            or self._get_config_from_file("keycloakClientId", "")
            or self._get_config_from_file("keycloak_client_id", "")
            or self._get_config_from_file("client_id", "")
        )
        client_secret = (
            keycloak.get("client_secret")
            or keycloak.get("clientSecret")
            or self._get_config_from_file("keycloak_client_secret", "")
            or self._get_config_from_file("client_secret", "")
        )

        if refresh_token:
            refresh_payload = {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id
            }
            if client_secret:
                refresh_payload["client_secret"] = client_secret
            token_response = self._request_token(token_endpoint, refresh_payload)
            if isinstance(token_response, dict) and token_response.get("access_token"):
                self._store_tokens(token_response)
                return token_response.get("access_token")

        if not interactive:
            log_to_file("Access token unavailable (interactive login disabled for this flow)")
            return None

        now = time.time()
        with self._auth_prompt_lock:
            if self._auth_prompt_in_progress or (now - self._auth_prompted_at) < 30:
                log_to_file("Auth prompt suppressed (already shown recently)")
                return None
            self._auth_prompt_in_progress = True
            self._auth_prompted_at = now
        try:
            auth_code_token = self._authorization_code_flow(config_data)
        finally:
            with self._auth_prompt_lock:
                self._auth_prompt_in_progress = False
        if auth_code_token:
            return auth_code_token

        log_to_file("Authentication aborted: no token obtained from browser SSO flow")
        return None

    def _sync_keycloak_from_settings(self, settings, config_data=None):
        keycloak_src = None

        def _flat_keycloak(source):
            if not isinstance(source, dict):
                return None
            flat = {
                "issuerUrl": (
                    source.get("keycloakIssuerUrl")
                    or source.get("issuerUrl")
                    or source.get("issuerURL")
                    or source.get("issuer_url")
                    or source.get("keycloak_base_url")
                    or source.get("issuer")
                ),
                "realm": (
                    source.get("keycloakRealm")
                    or source.get("keycloak_realm")
                    or source.get("realm")
                ),
                "clientId": (
                    source.get("keycloakClientId")
                    or source.get("keycloak_client_id")
                    or source.get("clientId")
                    or source.get("client_id")
                ),
                "clientSecret": (
                    source.get("keycloak_client_secret")
                    or source.get("clientSecret")
                    or source.get("client_secret")
                ),
                "authorization_endpoint": (
                    source.get("keycloakAuthorizationEndpoint")
                    or source.get("keycloak_authorization_endpoint")
                    or source.get("authorization_endpoint")
                    or source.get("authorizationEndpoint")
                    or source.get("auth_endpoint")
                    or source.get("authEndpoint")
                    or source.get("auth_url")
                    or source.get("authUrl")
                    or source.get("auth")
                ),
                "token_endpoint": (
                    source.get("keycloakTokenEndpoint")
                    or source.get("keycloak_token_endpoint")
                    or source.get("token_endpoint")
                    or source.get("tokenEndpoint")
                    or source.get("token_url")
                    or source.get("tokenUrl")
                    or source.get("token")
                ),
                "userinfo_endpoint": (
                    source.get("keycloakUserinfoEndpoint")
                    or source.get("keycloak_userinfo_endpoint")
                    or source.get("userinfo_endpoint")
                    or source.get("userinfoEndpoint")
                    or source.get("user_info_endpoint")
                    or source.get("userInfoEndpoint")
                    or source.get("userinfo")
                ),
                "redirect_uri": (
                    source.get("keycloak_redirect_uri")
                    or source.get("redirect_uri")
                    or source.get("redirectUri")
                ),
                "allowed_redirect_uri": (
                    source.get("keycloak_allowed_redirect_uri")
                    or source.get("allowed_redirect_uri")
                    or source.get("allowedRedirectUri")
                ),
            }
            if any(v is not None and str(v).strip() for v in flat.values()):
                return flat
            return None

        if isinstance(settings, dict):
            if isinstance(settings.get("keycloak"), dict):
                keycloak_src = settings.get("keycloak")
            elif isinstance(settings.get("endpoints"), dict) and isinstance(settings.get("endpoints", {}).get("keycloak"), dict):
                keycloak_src = settings.get("endpoints", {}).get("keycloak")
            if keycloak_src is None:
                keycloak_src = _flat_keycloak(settings)
        if keycloak_src is None and isinstance(config_data, dict):
            candidate = config_data.get("keycloak")
            if not isinstance(candidate, dict):
                endpoints = config_data.get("endpoints", {}) if isinstance(config_data.get("endpoints", {}), dict) else {}
                candidate = endpoints.get("keycloak")
            if isinstance(candidate, dict):
                keycloak_src = candidate
            if keycloak_src is None:
                keycloak_src = _flat_keycloak(config_data)
        if not isinstance(keycloak_src, dict):
            return
        keycloak_map = {
            "keycloakIssuerUrl": (
                keycloak_src.get("issuerUrl")
                or keycloak_src.get("issuerURL")
                or keycloak_src.get("keycloakIssuerUrl")
                or keycloak_src.get("issuer_url")
                or keycloak_src.get("issuerUri")
                or keycloak_src.get("issuerURI")
                or keycloak_src.get("issuer")
                or keycloak_src.get("baseUrl")
                or keycloak_src.get("base_url")
                or keycloak_src.get("url")
            ),
            "keycloakRealm": (
                keycloak_src.get("realm")
                or keycloak_src.get("keycloakRealm")
                or keycloak_src.get("keycloak_realm")
            ),
            "keycloakClientId": (
                keycloak_src.get("client_id")
                or keycloak_src.get("clientId")
                or keycloak_src.get("clientID")
                or keycloak_src.get("keycloakClientId")
            ),
            "keycloak_client_secret": (
                keycloak_src.get("client_secret")
                or keycloak_src.get("clientSecret")
                or keycloak_src.get("keycloakClientSecret")
            ),
            "keycloakAuthorizationEndpoint": (
                keycloak_src.get("authorization_endpoint")
                or keycloak_src.get("authorizationEndpoint")
                or keycloak_src.get("keycloakAuthorizationEndpoint")
                or keycloak_src.get("auth_endpoint")
                or keycloak_src.get("authEndpoint")
                or keycloak_src.get("auth_url")
                or keycloak_src.get("authUrl")
                or keycloak_src.get("auth")
            ),
            "keycloakTokenEndpoint": (
                keycloak_src.get("token_endpoint")
                or keycloak_src.get("tokenEndpoint")
                or keycloak_src.get("keycloakTokenEndpoint")
                or keycloak_src.get("token_url")
                or keycloak_src.get("tokenUrl")
                or keycloak_src.get("token")
            ),
            "keycloakUserinfoEndpoint": (
                keycloak_src.get("userinfo_endpoint")
                or keycloak_src.get("userinfoEndpoint")
                or keycloak_src.get("keycloakUserinfoEndpoint")
                or keycloak_src.get("user_info_endpoint")
                or keycloak_src.get("userInfoEndpoint")
                or keycloak_src.get("userinfo")
            ),
            "keycloak_redirect_uri": (
                keycloak_src.get("redirect_uri")
                or keycloak_src.get("redirectUri")
                or keycloak_src.get("keycloak_redirect_uri")
            ),
            "keycloak_allowed_redirect_uri": (
                keycloak_src.get("allowed_redirect_uri")
                or keycloak_src.get("allowedRedirectUri")
                or keycloak_src.get("keycloak_allowed_redirect_uri")
            ),
        }
        for target_key, value in keycloak_map.items():
            if value is None:
                continue
            text = str(value).strip()
            if not text:
                continue
            try:
                current = str(self._get_config_from_file(target_key, "") or "").strip()
            except Exception:
                current = ""
            if not current:
                try:
                    self.set_config(target_key, text)
                except Exception:
                    pass

    def _sync_keycloak_from_config(self, config_data):
        settings = None
        if isinstance(config_data, dict):
            config_obj = config_data.get("config")
            if isinstance(config_obj, dict):
                settings = config_obj
            else:
                settings = self._select_settings(config_data)
        self._sync_keycloak_from_settings(settings if isinstance(settings, dict) else {}, config_data=config_data)
