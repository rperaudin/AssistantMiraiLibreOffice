import json
import os
import re
import threading
import time
import uno
import unohelper
import webbrowser

from ..constants import _UI, log_to_file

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

class UiMixin:
    _thinking_widget = None
    _thinking_container = None
    _thinking_dots_count = 0
    _FALLBACK_PROMPTS = [
        "Corrige lâ€™orthographe et la grammaire.",
        "Reformule en style formel et concis.",
        "Simplifie pour un public non spÃ©cialiste.",
        "Rends le texte plus clair avec des phrases courtes.",
        "Transforme en style administratif.",
        "Rends la formulation plus positive et professionnelle.",
        "RÃ©organise pour amÃ©liorer la logique et la structure.",
        "Supprime les rÃ©pÃ©titions et les tournures lourdes.",
        "Rends le texte plus convaincant sans changer le sens.",
        "RÃ©sume le contenu en gardant lâ€™essentiel.",
    ]
    _thinking_widget = None
    _thinking_container = None
    _thinking_dots_count = 0

    def _show_thinking(self):
        """Show a small floating window with the plume icon
        and an animated 'MIrAI rÃ©flÃ©chit...' label.
        Minimal chrome: no close button, not sizeable, empty title."""
        try:
            self._close_thinking()
            from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
            ctx = uno.getComponentContext()
            sm = ctx.getServiceManager()
            def _cr(n):
                return sm.createInstanceWithContext(n, ctx)

            W, H = 180, 64
            dlg = _cr("com.sun.star.awt.UnoControlDialog")
            dlg_m = _cr("com.sun.star.awt.UnoControlDialogModel")
            dlg.setModel(dlg_m)
            dlg.setVisible(False)
            dlg.setTitle("")
            dlg.setPosSize(0, 0, W, H, SIZE)
            try:
                dlg_m.BackgroundColor = 0xFFFFFF
                dlg_m.Closeable = False
                dlg_m.Sizeable = False
                dlg_m.Moveable = True
            except Exception:
                pass

            def _add(name, ctrl_type, x, y, w, h, props):
                m = dlg_m.createInstance(
                    "com.sun.star.awt.UnoControl" + ctrl_type + "Model")
                dlg_m.insertByName(name, m)
                c = dlg.getControl(name)
                c.setPosSize(x, y, w, h, POSSIZE)
                for k, v in props.items():
                    try:
                        setattr(m, k, v)
                    except Exception:
                        pass
                return c

            # Icon
            plume_path = os.path.join(
                _MIRAI_DIR, "icons", "plume.png")
            plume_url = ""
            if os.path.exists(plume_path):
                plume_url = uno.systemPathToFileUrl(plume_path)
            _add("img_plume", "ImageControl", 6, 6, 48, 48, {
                "ImageURL": plume_url,
                "BackgroundColor": 0xFFFFFF,
                "Border": 0,
                "ScaleImage": True,
            })

            # Label "MIrAI"
            from com.sun.star.awt.FontWeight import BOLD
            _add("lbl_thinking", "FixedText", 60, 10, W - 68, 20, {
                "Label": "MIrAI",
                "FontHeight": 11,
                "FontWeight": BOLD,
                "TextColor": _UI["primary"],
                "BackgroundColor": 0xFFFFFF,
            })

            # Sub-label "rÃ©flÃ©chit..."
            from com.sun.star.awt.FontSlant import ITALIC
            _add("lbl_dots", "FixedText", 60, 32, W - 68, 18, {
                "Label": "rÃ©flÃ©chit...",
                "FontHeight": 9,
                "FontSlant": ITALIC,
                "TextColor": _UI["text_secondary"],
                "BackgroundColor": 0xFFFFFF,
            })

            # Position: centered horizontally, 2/3 down the document window
            frame = _cr("com.sun.star.frame.Desktop").getCurrentFrame()
            window = frame.getContainerWindow() if frame else None
            toolkit = _cr("com.sun.star.awt.Toolkit")
            dlg.createPeer(toolkit, window)
            if window:
                ps = window.getPosSize()
                _x = ps.X + (ps.Width - W) // 2
                _y = ps.Y + int(ps.Height * 2 / 3) - H // 2
                dlg.setPosSize(_x, _y, 0, 0, POS)
            dlg.setVisible(True)
            self._thinking_widget = dlg
            self._thinking_container = dlg
            self._thinking_dots_count = 0

            try:
                toolkit.processEventsToIdle()
            except Exception:
                pass
        except Exception:
            pass

    def _update_thinking_dots(self):
        """Animate the dots on the thinking widget (call from main loop)."""
        if not self._thinking_container:
            return
        try:
            self._thinking_dots_count = (self._thinking_dots_count + 1) % 4
            dots = "." * (self._thinking_dots_count + 1)
            lbl = self._thinking_container.getControl("lbl_dots")
            if lbl:
                lbl.getModel().Label = f"rÃ©flÃ©chit{dots}"
        except Exception:
            pass

    def _close_thinking(self):
        """Close the thinking widget if open."""
        try:
            if self._thinking_container:
                self._thinking_container.dispose()
        except Exception:
            pass
        try:
            if self._thinking_widget:
                self._thinking_widget.setVisible(False)
                self._thinking_widget.dispose()
        except Exception:
            pass
        self._thinking_widget = None
        self._thinking_container = None

    def _show_message(self, title, message):
        try:
            toolkit = self.ctx.getServiceManager().createInstanceWithContext(
                "com.sun.star.awt.Toolkit", self.ctx
            )
            frame = self.desktop.getCurrentFrame() if self.desktop else None
            window = frame.getContainerWindow() if frame else None
            if not window:
                return
            from com.sun.star.awt.MessageBoxType import MESSAGEBOX
            try:
                box = toolkit.createMessageBox(
                    window,
                    uno.createUnoStruct("com.sun.star.awt.Rectangle"),
                    MESSAGEBOX,
                    MSG_BUTTONS.BUTTONS_OK,
                    str(title),
                    str(message)
                )
            except Exception:
                box = toolkit.createMessageBox(
                    window,
                    MESSAGEBOX,
                    MSG_BUTTONS.BUTTONS_OK,
                    str(title),
                    str(message)
                )
            box.execute()
            box.dispose()
        except Exception as e:
            log_to_file(f"Failed to show message box: {str(e)}")

    def _confirm_message(self, title, message):
        try:
            toolkit = self.ctx.getServiceManager().createInstanceWithContext(
                "com.sun.star.awt.Toolkit", self.ctx
            )
            frame = self.desktop.getCurrentFrame() if self.desktop else None
            window = frame.getContainerWindow() if frame else None
            if not window:
                return False
            from com.sun.star.awt.MessageBoxType import MESSAGEBOX
            try:
                box = toolkit.createMessageBox(
                    window,
                    uno.createUnoStruct("com.sun.star.awt.Rectangle"),
                    MESSAGEBOX,
                    MSG_BUTTONS.BUTTONS_OK_CANCEL,
                    str(title),
                    str(message)
                )
            except Exception:
                box = toolkit.createMessageBox(
                    window,
                    MESSAGEBOX,
                    MSG_BUTTONS.BUTTONS_OK_CANCEL,
                    str(title),
                    str(message)
                )
            result = box.execute()
            box.dispose()
            return result == 1
        except Exception as e:
            log_to_file(f"Failed to show confirm box: {str(e)}")
        return False

    def _show_enrollment_wizard(self):
        """Multi-step enrollment wizard (steps 1-3 clickable, 4-5 automatic).

        Returns (proceed, dialog, toolkit, update_fn, state) so the caller can
        keep the dialog alive for the auth-wait and enrollment phases.
        On cancellation or error falls back to (False, None, None, None, None).
        """
        try:
            from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
            ctx = uno.getComponentContext()
            create = ctx.getServiceManager().createInstanceWithContext

            WIDTH = 560
            HEIGHT = 500
            MARGIN = 24
            IMG_SIZE = 80
            BTN_W = 175
            BTN_H = 32
            TOTAL_STEPS = 5  # 3 clickable + 2 automatic

            wizard_steps = [
                {
                    "title": "Bienvenue dans IA'ssistant by MIrAI",
                    "text": (
                        "Votre assistant IA pour LibreOffice est presque prÃªt !\n\n"
                        "IA'ssistant vous aide Ã  rÃ©diger, reformuler, rÃ©sumer\n"
                        "et enrichir vos documents en toute simplicitÃ©.\n\n"
                        "Pour activer les fonctionnalitÃ©s IA, une courte\n"
                        "procÃ©dure d'enrÃ´lement sÃ©curisÃ© est nÃ©cessaire.\n\n"
                        "Cela ne prend que quelques secondes."
                    ),
                    "btn_next": "Commencer",
                    "btn_cancel": "Plus tard",
                    "step_label": "Ã‰tape 1/5 â€” PrÃ©sentation",
                },
                {
                    "title": "Connexion sÃ©curisÃ©e",
                    "text": (
                        "Cliquez sur Â« Ouvrir le navigateur Â» pour vous connecter.\n\n"
                        "  â€¢ Votre navigateur s'ouvrira sur la page de connexion MIrAI\n"
                        "  â€¢ AprÃ¨s connexion, revenez dans LibreOffice\n"
                        "  â€¢ L'enrÃ´lement se fera automatiquement\n\n"
                        "Vos donnÃ©es restent protÃ©gÃ©es :\n"
                        "aucun mot de passe n'est stockÃ© par le plugin."
                    ),
                    "btn_next": "Ouvrir le navigateur",
                    "btn_cancel": "Annuler",
                    "step_label": "Ã‰tape 2/5 â€” Authentification",
                },
            ]

            result = {"proceed": False, "step": 0, "cancelled": False}

            dialog = create("com.sun.star.awt.UnoControlDialog", ctx)
            dialog_model = create("com.sun.star.awt.UnoControlDialogModel", ctx)
            dialog.setModel(dialog_model)
            dialog.setVisible(False)
            dialog.setTitle("IA'ssistant by MIrAI")
            dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)

            def add_control(name, ctrl_type, x, y, w, h, props):
                try:
                    model = dialog_model.createInstance(
                        "com.sun.star.awt.UnoControl" + ctrl_type + "Model")
                    dialog_model.insertByName(name, model)
                    ctrl = dialog.getControl(name)
                    ctrl.setPosSize(x, y, w, h, POSSIZE)
                    for k, v in props.items():
                        try:
                            setattr(model, k, v)
                        except Exception:
                            pass
                    return ctrl
                except Exception as e:
                    log_to_file(f"Wizard control error: {name} {str(e)}")
                    return None

            # Mascot image (centred, top)
            logo_path = os.path.join(_MIRAI_DIR, "..", "..", "assets", "logo.png")
            if not os.path.exists(logo_path):
                logo_path = os.path.join(_MIRAI_DIR, "icons", "iassistant.png")
            if os.path.exists(logo_path):
                logo_url = uno.systemPathToFileUrl(os.path.abspath(logo_path))
                img_x = (WIDTH - IMG_SIZE) // 2
                add_control("wiz_logo", "ImageControl", img_x, 8,
                            IMG_SIZE, IMG_SIZE, {
                                "ImageURL": logo_url,
                                "Border": 0,
                                "ScaleImage": True
                            })

            # Title (centred, just below image)
            title_y = 8 + IMG_SIZE + 6
            add_control("wiz_title", "FixedText", MARGIN, title_y,
                        WIDTH - MARGIN * 2, 22, {
                            "Label": wizard_steps[0]["title"],
                            "Align": 1,
                            "NoLabel": True,
                            "FontHeight": 13,
                            "FontWeight": 150,
                        })

            # Bottom controls zone: step + bar + buttons = ~40px above dialog bottom
            bottom_zone_h = 16 + 18 + 4 + 16 + BTN_H + 20  # step + gap + bar + gap + btn + margin
            bottom_start_y = HEIGHT - bottom_zone_h

            # Body text â€” centred vertically between title and bottom controls
            text_top = title_y + 26
            text_h = bottom_start_y - text_top - 6
            add_control("wiz_text", "FixedText", MARGIN + 10, text_top,
                        WIDTH - MARGIN * 2 - 20, text_h, {
                            "Label": wizard_steps[0]["text"],
                            "MultiLine": True,
                            "NoLabel": True,
                            "FontHeight": 10,
                        })

            # Step indicator
            step_y = bottom_start_y
            add_control("wiz_step", "FixedText", MARGIN, step_y,
                        WIDTH - MARGIN * 2, 16, {
                            "Label": wizard_steps[0]["step_label"],
                            "Align": 1,
                            "NoLabel": True,
                            "TextColor": 0x888888,
                            "FontHeight": 9,
                        })

            # Progress bar
            bar_y = step_y + 18
            bar_w = WIDTH - MARGIN * 2
            add_control("wiz_bar_bg", "FixedText", MARGIN, bar_y,
                        bar_w, 4, {"Label": "", "BackgroundColor": 0xE0E0E0, "NoLabel": True})
            progress_w = bar_w // TOTAL_STEPS
            add_control("wiz_bar_fill", "FixedText", MARGIN, bar_y,
                        progress_w, 4, {"Label": "", "BackgroundColor": 0x2255AA, "NoLabel": True})

            # Buttons
            btn_y = bar_y + 16
            btn_cancel_x = WIDTH // 2 - BTN_W - 10
            btn_next_x = WIDTH // 2 + 10

            add_control("wiz_btn_cancel", "Button", btn_cancel_x, btn_y,
                        BTN_W, BTN_H, {
                            "Label": wizard_steps[0]["btn_cancel"],
                            "Name": "wiz_cancel",
                        })
            add_control("wiz_btn_next", "Button", btn_next_x, btn_y,
                        BTN_W, BTN_H, {
                            "Label": wizard_steps[0]["btn_next"],
                            "Name": "wiz_next",
                            "DefaultButton": True,
                        })

            dialog.setPosSize(0, 0, WIDTH, btn_y + BTN_H + 20, SIZE)

            frame = create("com.sun.star.frame.Desktop", ctx).getCurrentFrame()
            window = frame.getContainerWindow() if frame else None
            toolkit = create("com.sun.star.awt.Toolkit", ctx)
            dialog.createPeer(toolkit, window)
            if window:
                ps = window.getPosSize()
                _x = ps.Width // 2 - WIDTH // 2
                _y = ps.Height // 2 - HEIGHT // 2
                dialog.setPosSize(_x, _y, 0, 0, POS)

            def _update_step(step_idx):
                step = wizard_steps[step_idx]
                try:
                    dialog.getControl("wiz_title").getModel().Label = step["title"]
                    dialog.getControl("wiz_title").getModel().TextColor = _UI["text"]
                    dialog.getControl("wiz_text").getModel().Label = step["text"]
                    dialog.getControl("wiz_step").getModel().Label = step["step_label"]
                    dialog.getControl("wiz_btn_next").getModel().Label = step["btn_next"]
                    dialog.getControl("wiz_btn_next").getModel().Enabled = True
                    dialog.getControl("wiz_btn_cancel").getModel().Label = step["btn_cancel"]
                    dialog.getControl("wiz_btn_cancel").getModel().Enabled = True
                    fill_w = (WIDTH - MARGIN * 2) * (step_idx + 1) // TOTAL_STEPS
                    dialog.getControl("wiz_bar_fill").setPosSize(
                        MARGIN, 0, fill_w, 4, SIZE)
                    toolkit.processEventsToIdle()
                except Exception as e:
                    log_to_file(f"Wizard update step error: {str(e)}")

            def _update_custom(title, text, step_label, step_num,
                               btn_next=None, btn_cancel=None, title_color=None):
                """Update wizard to an automatic step (steps 4-5).

                setVisible() is unreliable after execute() has returned in UNO,
                so visibility is controlled via Enabled only.
                """
                try:
                    dialog.getControl("wiz_title").getModel().Label = title
                    dialog.getControl("wiz_title").getModel().TextColor = (
                        title_color if title_color is not None else _UI["text"]
                    )
                    dialog.getControl("wiz_text").getModel().Label = text
                    dialog.getControl("wiz_step").getModel().Label = step_label
                    fill_w = (WIDTH - MARGIN * 2) * step_num // TOTAL_STEPS
                    dialog.getControl("wiz_bar_fill").setPosSize(MARGIN, 0, fill_w, 4, SIZE)
                    dialog.getControl("wiz_btn_next").getModel().Label = btn_next if btn_next else ""
                    dialog.getControl("wiz_btn_next").getModel().Enabled = bool(btn_next)
                    dialog.getControl("wiz_btn_cancel").getModel().Label = btn_cancel if btn_cancel else ""
                    dialog.getControl("wiz_btn_cancel").getModel().Enabled = bool(btn_cancel)
                    # Center next button when cancel is hidden; push cancel off-screen
                    try:
                        if btn_cancel:
                            dialog.getControl("wiz_btn_cancel").setPosSize(
                                btn_cancel_x, btn_y, BTN_W, BTN_H, POSSIZE)
                            dialog.getControl("wiz_btn_next").setPosSize(
                                btn_next_x, btn_y, BTN_W, BTN_H, POSSIZE)
                        else:
                            # Move cancel off-screen so it doesn't overlap
                            dialog.getControl("wiz_btn_cancel").setPosSize(
                                -BTN_W - 10, btn_y, BTN_W, BTN_H, POSSIZE)
                            dialog.getControl("wiz_btn_next").setPosSize(
                                (WIDTH - BTN_W) // 2, btn_y, BTN_W, BTN_H, POSSIZE)
                    except Exception:
                        pass
                    toolkit.processEventsToIdle()
                except Exception as e:
                    log_to_file(f"Wizard custom step error: {str(e)}")

            class WizardNextListener(unohelper.Base, XActionListener):
                def actionPerformed(self, event):
                    result["step"] += 1
                    if result["step"] < len(wizard_steps):
                        _update_step(result["step"])
                    else:
                        # All clickable steps done â€” end modal loop, keep dialog alive
                        result["proceed"] = True
                        try:
                            dialog.endExecute()
                        except Exception:
                            pass

                def disposing(self, event):
                    pass

            class WizardCancelListener(unohelper.Base, XActionListener):
                def actionPerformed(self, event):
                    result["proceed"] = False
                    result["cancelled"] = True
                    try:
                        dialog.endExecute()
                    except Exception:
                        pass

                def disposing(self, event):
                    pass

            btn_next = dialog.getControl("wiz_btn_next")
            btn_cancel = dialog.getControl("wiz_btn_cancel")
            if btn_next:
                btn_next.addActionListener(WizardNextListener())
            if btn_cancel:
                btn_cancel.addActionListener(WizardCancelListener())

            dialog.setVisible(True)
            dialog.execute()
            # dialog.execute() returned â€” dialog is still alive, just the modal loop exited

            if result.get("cancelled") or not result["proceed"]:
                try:
                    dialog.setVisible(False)
                    dialog.dispose()
                except Exception:
                    pass
                log_to_file("Enrollment wizard cancelled by user")
                return False, None, None, None, None

            log_to_file("Enrollment wizard steps 1-3 completed, keeping dialog for automatic steps")
            # After execute() returns, UNO hides the dialog â€” re-show it for steps 4-5
            try:
                dialog.setVisible(True)
            except Exception:
                pass
            return True, dialog, toolkit, _update_custom, result

        except Exception as e:
            log_to_file(f"Enrollment wizard failed, falling back to confirm: {str(e)}")
            proceed = self._confirm_message(
                "Connexion MIrAI requise",
                "Vous allez Ãªtre redirigÃ© vers la page de connexion MIrAI.\n\n"
                "Voulez-vous continuer ?"
            )
            return proceed, None, None, None, None

    def _show_message_and_open_settings(self, title, message):
        try:
            toolkit = self.ctx.getServiceManager().createInstanceWithContext(
                "com.sun.star.awt.Toolkit", self.ctx
            )
            frame = self.desktop.getCurrentFrame() if self.desktop else None
            window = frame.getContainerWindow() if frame else None
            if not window:
                return
            from com.sun.star.awt.MessageBoxType import MESSAGEBOX
            try:
                box = toolkit.createMessageBox(
                    window,
                    uno.createUnoStruct("com.sun.star.awt.Rectangle"),
                    MESSAGEBOX,
                    MSG_BUTTONS.BUTTONS_OK_CANCEL,
                    str(title),
                    str(message)
                )
            except Exception:
                box = toolkit.createMessageBox(
                    window,
                    MESSAGEBOX,
                    MSG_BUTTONS.BUTTONS_OK_CANCEL,
                    str(title),
                    str(message)
                )
            result = box.execute()
            box.dispose()
            if result == 1:
                try:
                    self.settings_box("Settings")
                except Exception:
                    pass
        except Exception as e:
            log_to_file(f"Failed to show message box: {str(e)}")

    def proxy_settings_box(self, title="Proxy", x=None, y=None):
        WIDTH = 640
        HORI_MARGIN = 16
        VERT_MARGIN = 12
        LABEL_HEIGHT = 20
        EDIT_HEIGHT = 28
        BUTTON_WIDTH = 140
        BUTTON_HEIGHT = 30
        HORI_SEP = 10
        VERT_SEP = 8
        import uno
        from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
        from com.sun.star.awt.PushButtonType import OK, CANCEL
        from com.sun.star.util.MeasureUnit import TWIP
        ctx = uno.getComponentContext()
        def create(name):
            return ctx.getServiceManager().createInstanceWithContext(name, ctx)
        dialog = create("com.sun.star.awt.UnoControlDialog")
        dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
        dialog.setModel(dialog_model)
        dialog.setVisible(False)
        dialog.setTitle(title)

        def add(name, type, x_, y_, width_, height_, props):
            try:
                model = dialog_model.createInstance("com.sun.star.awt.UnoControl" + type + "Model")
            except Exception as e:
                log_to_file(f"Dialog control type unsupported: name={name} type={type} error={str(e)}")
                return None
            try:
                dialog_model.insertByName(name, model)
            except Exception as e:
                log_to_file(f"Dialog insert failed: name={name} type={type} error={str(e)}")
                return None
            control = dialog.getControl(name)
            try:
                control.setPosSize(x_, y_, width_, height_, POSSIZE)
            except Exception as e:
                log_to_file(f"Dialog size failed: name={name} type={type} error={str(e)}")
            for key, value in props.items():
                try:
                    setattr(model, key, value)
                except Exception as e:
                    log_to_file(f"Dialog prop unsupported: control={name} type={type} prop={key} error={str(e)}")
            return control

        cfg = self._get_proxy_config()
        lo = self._lo_proxy_settings()
        proxy_url_value = cfg["proxy_url"]
        if not proxy_url_value and lo["host"]:
            proxy_url_value = f"{lo['host']}:{lo['port']}" if lo["port"] else lo["host"]

        HEIGHT = VERT_MARGIN * 2 + (LABEL_HEIGHT + EDIT_HEIGHT + VERT_SEP) * 5 + BUTTON_HEIGHT * 2 + VERT_SEP * 6 + 20
        dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)

        current_y = VERT_MARGIN
        # Section header
        add("label_proxy", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": "ParamÃ¨tres proxy", "NoLabel": True,
            "FontHeight": _UI["font_section"],
            "TextColor": _UI["primary"],
            "FontWeight": 150,
        })
        current_y += LABEL_HEIGHT + VERT_SEP

        add("label_enabled", "FixedText", HORI_MARGIN, current_y, 200, LABEL_HEIGHT, {
            "Label": "Utiliser un proxy :", "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text"],
        })
        chk_enabled = add("chk_enabled", "CheckBox", HORI_MARGIN + 210, current_y, 50, LABEL_HEIGHT,
            {"State": 1 if cfg["enabled"] else 0})
        current_y += LABEL_HEIGHT + VERT_SEP

        add("label_url", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": "Proxy (host:port) :", "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text"],
        })
        current_y += LABEL_HEIGHT + VERT_SEP
        edit_url = add("edit_url", "Edit", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {
            "Text": proxy_url_value, "BackgroundColor": _UI["bg_input"],
        })
        current_y += EDIT_HEIGHT + VERT_SEP * 2

        add("label_user", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": "Login proxy (optionnel) :", "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text_secondary"],
        })
        current_y += LABEL_HEIGHT + VERT_SEP
        edit_user = add("edit_user", "Edit", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {
            "Text": cfg["username"], "BackgroundColor": _UI["bg_input"],
        })
        current_y += EDIT_HEIGHT + VERT_SEP * 2

        add("label_pass", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": "Mot de passe proxy (optionnel) :", "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text_secondary"],
        })
        current_y += LABEL_HEIGHT + VERT_SEP
        edit_pass = add("edit_pass", "Edit", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {
            "Text": cfg["password"], "EchoChar": ord("*"),
            "BackgroundColor": _UI["bg_input"],
        })
        current_y += EDIT_HEIGHT + VERT_SEP * 2

        add("label_insecure", "FixedText", HORI_MARGIN, current_y, 260, LABEL_HEIGHT, {
            "Label": "Autoriser HTTPS sans vÃ©rification (-k) :", "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text"],
        })
        chk_insecure = add("chk_insecure", "CheckBox", HORI_MARGIN + 270, current_y, 50, LABEL_HEIGHT,
            {"State": 1 if cfg["allow_insecure_ssl"] else 0})
        current_y += LABEL_HEIGHT + VERT_SEP * 2

        # Separator
        add("line_lo_info", "FixedLine", HORI_MARGIN, current_y,
            WIDTH - HORI_MARGIN * 2, 2, {})
        current_y += VERT_SEP

        lo_text = "Proxy LibreOffice : "
        if lo["enabled"] and lo["host"]:
            lo_text += f"{lo['host']}:{lo['port']}" if lo["port"] else lo["host"]
        else:
            lo_text += "dÃ©sactivÃ©"
        add("label_lo", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": lo_text, "NoLabel": True,
            "FontHeight": _UI["font_small"],
            "TextColor": _UI["text_light"],
        })
        current_y += LABEL_HEIGHT + VERT_SEP * 2

        btn_test = add("btn_test", "Button", HORI_MARGIN, current_y, BUTTON_WIDTH + 20, BUTTON_HEIGHT, {
            "Label": "Tester connexion", "Name": "test_proxy",
            "FontHeight": _UI["font_small"],
        })
        btn_copy = add("btn_copy", "Button", HORI_MARGIN + BUTTON_WIDTH + 30, current_y, BUTTON_WIDTH + 40, BUTTON_HEIGHT, {
            "Label": "Copier depuis LibreOffice", "Name": "copy_lo",
            "FontHeight": _UI["font_small"],
        })
        current_y += BUTTON_HEIGHT + VERT_SEP * 2

        # Separator
        add("line_before_proxy_btns", "FixedLine", HORI_MARGIN, current_y,
            WIDTH - HORI_MARGIN * 2, 2, {})
        current_y += VERT_SEP

        add("btn_ok", "Button", WIDTH - HORI_MARGIN - BUTTON_WIDTH * 2 - HORI_SEP, current_y,
            BUTTON_WIDTH, BUTTON_HEIGHT, {
                "PushButtonType": OK, "DefaultButton": True, "Label": "Enregistrer",
                "FontHeight": _UI["font_label"],
            })
        add("btn_cancel", "Button", WIDTH - HORI_MARGIN - BUTTON_WIDTH, current_y,
            BUTTON_WIDTH, BUTTON_HEIGHT, {
                "PushButtonType": CANCEL, "Label": "Annuler",
                "FontHeight": _UI["font_label"],
            })

        frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dialog.createPeer(create("com.sun.star.awt.Toolkit"), window)
        if not x is None and not y is None:
            ps = dialog.convertSizeToPixel(uno.createUnoStruct("com.sun.star.awt.Size", x, y), TWIP)
            _x, _y = ps.Width, ps.Height
        elif window:
            ps = window.getPosSize()
            _x = ps.Width / 2 - WIDTH / 2
            _y = ps.Height / 2 - HEIGHT / 2
        dialog.setPosSize(_x, _y, 0, 0, POS)

        class ProxyActionListener(unohelper.Base, XActionListener):
            def __init__(self, outer):
                self.outer = outer
            def actionPerformed(self, event):
                try:
                    command = getattr(event, "ActionCommand", "") or ""
                except Exception:
                    command = ""
                if not command:
                    try:
                        source = getattr(event, "Source", None)
                        command = getattr(source.getModel(), "Name", "") if source else ""
                    except Exception:
                        command = ""
                if command == "copy_lo":
                    try:
                        if lo["enabled"] and lo["host"]:
                            url = f"{lo['host']}:{lo['port']}" if lo["port"] else lo["host"]
                            edit_url.getModel().Text = url
                            chk_enabled.getModel().State = 1
                        else:
                            chk_enabled.getModel().State = 0
                    except Exception:
                        pass
                elif command == "test_proxy":
                    try:
                        proxy_cfg = {
                            "enabled": bool(chk_enabled.getModel().State),
                            "proxy_url": str(edit_url.getModel().Text).strip(),
                            "username": str(edit_user.getModel().Text).strip(),
                            "password": str(edit_pass.getModel().Text),
                            "allow_insecure_ssl": bool(chk_insecure.getModel().State),
                        }
                        ok, message = self.outer._test_proxy_connection(proxy_cfg)
                        self.outer._show_message("Test proxy", message if ok else f"Ã‰chec: {message}")
                    except Exception as e:
                        self.outer._show_message("Test proxy", f"Ã‰chec: {str(e)}")
            def disposing(self, event):
                return

        listener = ProxyActionListener(self)
        if btn_test:
            try:
                btn_test.addActionListener(listener)
                btn_test.getModel().ActionCommand = "test_proxy"
            except Exception:
                pass
        if btn_copy:
            try:
                btn_copy.addActionListener(listener)
                btn_copy.getModel().ActionCommand = "copy_lo"
            except Exception:
                pass

        result = {}
        if dialog.execute():
            try:
                result["proxy_enabled"] = bool(chk_enabled.getModel().State)
                result["proxy_url"] = str(edit_url.getModel().Text).strip()
                result["proxy_username"] = str(edit_user.getModel().Text).strip()
                result["proxy_password"] = str(edit_pass.getModel().Text)
                result["proxy_allow_insecure_ssl"] = bool(chk_insecure.getModel().State)
                self.set_config("proxy_enabled", result["proxy_enabled"])
                self.set_config("proxy_url", result["proxy_url"])
                self.set_config("proxy_username", result["proxy_username"])
                self.set_config("proxy_password", result["proxy_password"])
                self.set_config("proxy_allow_insecure_ssl", result["proxy_allow_insecure_ssl"])
            except Exception:
                pass
        dialog.dispose()
        return result
    def input_box(self,message, title="", default="", x=None, y=None, ok_label="OK", cancel_label="Annuler", always_on_top=False):
        """ Shows dialog with input box.
            @param message message to show on the dialog
            @param title window title
            @param default default value
            @param x optional dialog position in twips
            @param y optional dialog position in twips
            @return string if OK button pushed, otherwise zero length string
        """
        WIDTH = 720
        HORI_MARGIN = VERT_MARGIN = 8
        BUTTON_WIDTH = 100
        BUTTON_HEIGHT = 30
        HORI_SEP = VERT_SEP = 8
        LABEL_HEIGHT = 26
        EDIT_HEIGHT = 80
        HEIGHT = VERT_MARGIN * 2 + LABEL_HEIGHT + VERT_SEP + EDIT_HEIGHT + VERT_SEP + BUTTON_HEIGHT + VERT_MARGIN
        import uno
        from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
        from com.sun.star.awt.PushButtonType import OK, CANCEL
        from com.sun.star.util.MeasureUnit import TWIP
        ctx = uno.getComponentContext()
        def create(name):
            return ctx.getServiceManager().createInstanceWithContext(name, ctx)
        dialog = create("com.sun.star.awt.UnoControlDialog")
        dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
        dialog.setModel(dialog_model)
        try:
            dialog_model.BackgroundColor = 0xFFFFFF
        except Exception:
            pass
        if always_on_top:
            try:
                dialog_model.AlwaysOnTop = True
            except Exception:
                pass
            try:
                dialog_model.Closeable = True
            except Exception:
                pass
        dialog.setVisible(False)
        dialog.setTitle(title)
        dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)
        try:
            dialog.getModel().Sizeable = True
        except Exception:
            pass
        def add(name, type, x_, y_, width_, height_, props):
            try:
                model = dialog_model.createInstance("com.sun.star.awt.UnoControl" + type + "Model")
            except Exception as e:
                log_to_file(f"Dialog control type unsupported: name={name} type={type} error={str(e)}")
                return None
            try:
                dialog_model.insertByName(name, model)
            except Exception as e:
                log_to_file(f"Dialog insert failed: name={name} type={type} error={str(e)}")
                return None
            control = dialog.getControl(name)
            try:
                control.setPosSize(x_, y_, width_, height_, POSSIZE)
            except Exception as e:
                log_to_file(f"Dialog size failed: name={name} type={type} error={str(e)}")
            for key, value in props.items():
                try:
                    setattr(model, key, value)
                except Exception as e:
                    log_to_file(f"Dialog prop unsupported: control={name} type={type} prop={key} error={str(e)}")
            return control

        edit_y = VERT_MARGIN + LABEL_HEIGHT + VERT_SEP
        btn_y = edit_y + EDIT_HEIGHT + VERT_SEP
        try:
            dialog_model.BackgroundColor = _UI["bg"]
        except Exception:
            pass
        add("label", "FixedText", HORI_MARGIN, VERT_MARGIN, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": str(message), "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text"],
        })
        add("edit", "Edit", HORI_MARGIN, edit_y, WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {
            "Text": str(default), "MultiLine": True,
            "BackgroundColor": _UI["bg_input"],
        })
        add("btn_ok", "Button", WIDTH - HORI_MARGIN - BUTTON_WIDTH, btn_y,
                BUTTON_WIDTH, BUTTON_HEIGHT, {"PushButtonType": OK, "DefaultButton": True, "Label": ok_label})
        frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dialog.createPeer(create("com.sun.star.awt.Toolkit"), window)
        if not x is None and not y is None:
            ps = dialog.convertSizeToPixel(uno.createUnoStruct("com.sun.star.awt.Size", x, y), TWIP)
            _x, _y = ps.Width, ps.Height
        elif window:
            ps = window.getPosSize()
            _x = ps.Width / 2 - WIDTH / 2
            _y = ps.Height / 2 - HEIGHT / 2
        dialog.setPosSize(_x, _y, 0, 0, POS)
        edit = dialog.getControl("edit")
        edit.setSelection(uno.createUnoStruct("com.sun.star.awt.Selection", 0, len(str(default))))
        edit.setFocus()
        ret = edit.getModel().Text if dialog.execute() else ""
        dialog.dispose()
        return ret

    def _chunk_doc_paragraphs(self, doc):
        """Enumerate paragraphs and group into smart chunks for LLM processing.

        Break points (priority): page break > style change > empty paragraph >
        end-of-sentence punctuation > any paragraph boundary when over limit.
        """
        chunk_max = int(self.get_config("edit_chunk_max_chars", 3000))
        paragraphs = []
        enum = doc.Text.createEnumeration()
        while enum.hasMoreElements():
            para = enum.nextElement()
            if not para.supportsService("com.sun.star.text.Paragraph"):
                continue
            p_text = para.getString()
            p_style = ""
            p_break = False
            try:
                p_style = para.getPropertyValue("ParaStyleName")
            except Exception:
                pass
            try:
                bt = para.getPropertyValue("BreakType")
                # PAGE_BEFORE=4, PAGE_AFTER=5, PAGE_BOTH=6
                if hasattr(bt, 'value'):
                    p_break = bt.value in ("PAGE_BEFORE", "PAGE_AFTER", "PAGE_BOTH")
                else:
                    p_break = bt in (4, 5, 6)
            except Exception:
                pass
            paragraphs.append({
                "text": p_text, "style": p_style,
                "page_break": p_break, "obj": para,
            })

        if not paragraphs:
            return []

        chunks = []
        current_chunk = []
        current_len = 0
        prev_style = paragraphs[0]["style"]

        for p in paragraphs:
            p_len = len(p["text"]) + 1  # +1 for separator

            should_break = False
            if current_len > 0:
                if p["page_break"]:
                    should_break = True
                elif current_len + p_len > chunk_max:
                    should_break = True
                elif current_len > chunk_max * 0.6:
                    if p["style"] != prev_style:
                        should_break = True
                    elif p["text"].strip() == "":
                        should_break = True
                    elif current_chunk and current_chunk[-1]["text"].rstrip().endswith(
                            (".", "!", "?", "\u2026", ";")):
                        should_break = True

            if should_break and current_chunk:
                chunks.append(current_chunk)
                current_chunk = []
                current_len = 0

            current_chunk.append(p)
            current_len += p_len
            prev_style = p["style"]

        if current_chunk:
            chunks.append(current_chunk)

        return chunks

    @staticmethod
    def _parse_find_replace(text):
        """Parse <<<FIND>>>...<<<REPLACE>>>...<<<END>>> blocks from LLM output.

        Handles multiline FIND blocks by splitting them into per-line pairs
        (UNO's findFirst cannot match across paragraph boundaries).
        Also strips [Pn] markers the LLM may echo back from the prompt.
        """
        import re
        raw_blocks = re.findall(
            r'<<<FIND>>>\s*\n?(.*?)<<<REPLACE>>>\s*\n?(.*?)<<<END>>>',
            text, re.DOTALL,
        )
        # Strip [Pn] markers that may be echoed by the LLM
        _strip_pn = re.compile(r'^\[P\d+\]\s*', re.MULTILINE)
        result = []
        for f_raw, r_raw in raw_blocks:
            f_clean = _strip_pn.sub('', f_raw).strip()
            r_clean = _strip_pn.sub('', r_raw).strip()
            if not f_clean:
                continue
            # If FIND spans multiple lines, split into per-line pairs
            f_lines = f_clean.split('\n')
            r_lines = r_clean.split('\n')
            if len(f_lines) > 1:
                # Pair each FIND line with corresponding REPLACE line
                for i, fl in enumerate(f_lines):
                    fl = fl.strip()
                    if not fl:
                        continue
                    rl = r_lines[i].strip() if i < len(r_lines) else fl
                    result.append((fl, rl))
            else:
                result.append((f_clean, r_clean))
        return result

    def _run_whole_doc_edit(self, doc, user_input):
        """Edit the whole document chunk-by-chunk with surgical FIND/REPLACE."""
        chunks = self._chunk_doc_paragraphs(doc)
        if not chunks:
            self._show_message("Modification", "Document vide.")
            return

        log_to_file(f"WholeDocEdit: {len(chunks)} chunk(s)")

        system_prompt = (
            "Tu es un Ã©diteur de texte professionnel. "
            "Tu appliques les instructions sans poser de question. "
            "Tu rÃ©ponds UNIQUEMENT avec des blocs <<<FIND>>>...<<<REPLACE>>>...<<<END>>>. "
            "Si aucune modification n'est nÃ©cessaire, rÃ©ponds uniquement : <<<NOCHANGE>>>"
        )
        api_type = str(self.get_config("api_type", "completions")).lower()

        # â”€â”€ Wait dialog â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        wait_dialog = {"dialog": None, "bg": None, "label": None, "toolkit": None}
        cancelled = {"value": False}

        def _show_progress(chunk_idx, total):
            try:
                from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
                WIDTH, HEIGHT = 420, 160
                ctx = uno.getComponentContext()
                def _cr(n):
                    return ctx.getServiceManager().createInstanceWithContext(n, ctx)
                if not wait_dialog["dialog"]:
                    dlg = _cr("com.sun.star.awt.UnoControlDialog")
                    dlg_m = _cr("com.sun.star.awt.UnoControlDialogModel")
                    dlg.setModel(dlg_m)
                    dlg.setVisible(False)
                    dlg.setTitle("MIrAI â€“ Ã‰dition du document")
                    dlg.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)
                    try:
                        dlg_m.BackgroundColor = _UI["bg_accent"]
                    except Exception:
                        pass
                    def _add(name, typ, x, y, w, h, props):
                        m = dlg_m.createInstance("com.sun.star.awt.UnoControl" + typ + "Model")
                        dlg_m.insertByName(name, m)
                        c = dlg.getControl(name)
                        c.setPosSize(x, y, w, h, POSSIZE)
                        for k, v in props.items():
                            try:
                                setattr(m, k, v)
                            except Exception:
                                pass
                        return c
                    lbl = _add("lbl_progress", "FixedText", 8, 8, WIDTH - 16, 20, {
                        "Label": f"Bloc {chunk_idx + 1} / {total}...",
                        "FontHeight": _UI["font_label"],
                        "TextColor": _UI["primary"],
                    })
                    bg = _add("edit_stream", "Edit", 8, 34, WIDTH - 16, 80, {
                        "Text": "", "MultiLine": True, "ReadOnly": True,
                        "BackgroundColor": _UI["bg_accent"],
                        "TextColor": _UI["primary"],
                        "FontHeight": 7, "Border": 0,
                    })
                    btn = _add("btn_cancel", "Button", WIDTH // 2 - 50, 122, 100, 26, {
                        "Label": "Annuler",
                    })
                    class _CL(unohelper.Base, XActionListener):
                        def actionPerformed(self, ev):
                            cancelled["value"] = True
                        def disposing(self, ev):
                            pass
                    btn.addActionListener(_CL())
                    frame = _cr("com.sun.star.frame.Desktop").getCurrentFrame()
                    window = frame.getContainerWindow() if frame else None
                    toolkit = _cr("com.sun.star.awt.Toolkit")
                    dlg.createPeer(toolkit, window)
                    if window:
                        ps = window.getPosSize()
                        dlg.setPosSize(ps.Width // 2 - WIDTH // 2 + int(ps.Width * 0.15),
                                       ps.Height // 2 - HEIGHT // 2, 0, 0, POS)
                    dlg.setVisible(True)
                    wait_dialog["dialog"] = dlg
                    wait_dialog["bg"] = bg
                    wait_dialog["label"] = lbl
                    wait_dialog["toolkit"] = toolkit
                else:
                    wait_dialog["label"].getModel().Label = f"Bloc {chunk_idx + 1} / {total}..."
                    wait_dialog["bg"].getModel().Text = ""
                if wait_dialog["toolkit"]:
                    wait_dialog["toolkit"].processEventsToIdle()
            except Exception:
                pass

        stream_buf = {"text": ""}

        def _update_stream(chunk_text):
            if cancelled["value"]:
                return
            stream_buf["text"] += chunk_text
            if len(stream_buf["text"]) > 1200:
                stream_buf["text"] = stream_buf["text"][-1200:]
            try:
                if wait_dialog["bg"]:
                    wait_dialog["bg"].getModel().Text = stream_buf["text"]
                    # Auto-scroll to bottom
                    try:
                        end_pos = len(stream_buf["text"])
                        sel = uno.createUnoStruct("com.sun.star.awt.Selection", end_pos, end_pos)
                        wait_dialog["bg"].setSelection(sel)
                    except Exception:
                        pass
                if wait_dialog["toolkit"]:
                    wait_dialog["toolkit"].processEventsToIdle()
            except Exception:
                pass

        def _close_progress():
            try:
                if wait_dialog["dialog"]:
                    wait_dialog["dialog"].setVisible(False)
                    wait_dialog["dialog"].dispose()
            except Exception:
                pass

        # â”€â”€ Process each chunk â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        total_replacements = 0
        total_chunks = len(chunks)

        try:
            for chunk_idx, chunk in enumerate(chunks):
                if cancelled["value"]:
                    break
                # Build numbered paragraph list (skip empty paragraphs)
                numbered_lines = []
                for pi, p in enumerate(chunk):
                    if p["text"].strip():
                        numbered_lines.append(f"[P{pi + 1}] {p['text']}")
                if not numbered_lines:
                    continue
                chunk_text = "\n".join(numbered_lines)

                _show_progress(chunk_idx, total_chunks)
                stream_buf["text"] = ""

                prompt = (
                    f"TEXTE Ã€ MODIFIER (bloc {chunk_idx + 1}/{total_chunks}) :\n"
                    f"{chunk_text}\n\n"
                    f"INSTRUCTIONS : {user_input}\n\n"
                    "RÃˆGLES STRICTES :\n"
                    "- Chaque [Pn] est un paragraphe SÃ‰PARÃ‰\n"
                    "- Produis UN bloc <<<FIND>>>...<<<REPLACE>>>...<<<END>>> PAR PARAGRAPHE modifiÃ©\n"
                    "- Dans <<<FIND>>>, mets le texte EXACT et COMPLET du paragraphe (sans le [Pn])\n"
                    "- Dans <<<REPLACE>>>, mets le texte de remplacement\n"
                    "- Ne fusionne JAMAIS plusieurs paragraphes dans un seul bloc FIND\n"
                    "- Ne pose AUCUNE question, n'ajoute AUCUN commentaire\n"
                    "- Si aucune modification nÃ©cessaire : <<<NOCHANGE>>>\n"
                )

                accumulated = ""
                def _append(t):
                    nonlocal accumulated
                    accumulated += t
                    _update_stream(t)

                max_tokens = len(chunk_text) + int(
                    self.get_config("edit_selection_max_new_tokens", 15000))
                request = self.make_api_request(
                    prompt, system_prompt, max_tokens, api_type=api_type)
                self.stream_request(request, api_type, _append)

                if cancelled["value"]:
                    break

                if "<<<NOCHANGE>>>" in accumulated:
                    log_to_file(f"WholeDocEdit: chunk {chunk_idx + 1} â€“ no changes")
                    continue

                replacements = self._parse_find_replace(accumulated)
                log_to_file(
                    f"WholeDocEdit: chunk {chunk_idx + 1} â†’ "
                    f"{len(replacements)} replacement(s)")

                for find_text, replace_text in replacements:
                    try:
                        search = doc.createSearchDescriptor()
                        search.SearchRegularExpression = False
                        search.SearchString = find_text
                        found = doc.findFirst(search)
                        if found:
                            found.setString(replace_text)
                            total_replacements += 1
                        else:
                            log_to_file(
                                f"WholeDocEdit: not found: "
                                f"{find_text[:60]}...")
                    except Exception as e:
                        log_to_file(f"WholeDocEdit: replace error: {e}")
        finally:
            _close_progress()

        log_to_file(f"WholeDocEdit: done â€“ {total_replacements} replacement(s)")
        if cancelled["value"]:
            return
        if total_replacements == 0:
            self._show_message(
                "Modification",
                "Aucune modification applicable trouvÃ©e dans le document.")

    def _run_edit_selection(self, text, text_range, user_input):
        original_text = text_range.getString()
        if len(original_text.strip()) == 0:
            # No selection â†’ whole-document chunked edit (preserves styles)
            try:
                desktop = self.ctx.ServiceManager.createInstanceWithContext(
                    "com.sun.star.frame.Desktop", self.ctx)
                doc = desktop.getCurrentComponent()
                if doc and hasattr(doc, "Text"):
                    log_to_file("EditSelection: no selection â†’ whole-doc edit mode")
                    self._run_whole_doc_edit(doc, user_input)
                    return
            except Exception as e:
                log_to_file(f"EditSelection: whole-doc edit failed, fallback: {e}")

        wait_dialog = {"dialog": None, "bg": None, "toolkit": None}
        wait_buffer = {"text": "Contacte MIrAI..."}
        cancelled = {"value": False}
        def _show_wait():
            try:
                from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
                WIDTH = 420
                BUTTON_HEIGHT = 26
                HORI_MARGIN = VERT_MARGIN = 8
                LABEL_HEIGHT = 18
                VERT_SEP = 8
                BG_HEIGHT = 96
                HEIGHT = VERT_MARGIN * 2 + LABEL_HEIGHT + VERT_SEP + BG_HEIGHT + VERT_SEP + BUTTON_HEIGHT
                ctx = uno.getComponentContext()
                def create(name):
                    return ctx.getServiceManager().createInstanceWithContext(name, ctx)
                dialog = create("com.sun.star.awt.UnoControlDialog")
                dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
                dialog.setModel(dialog_model)
                dialog.setVisible(False)
                dialog.setTitle("MIrAI")
                dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)
                try:
                    dialog_model.BackgroundColor = _UI["bg_accent"]
                except Exception:
                    pass
                def add(name, type, x_, y_, width_, height_, props):
                    try:
                        model = dialog_model.createInstance("com.sun.star.awt.UnoControl" + type + "Model")
                        dialog_model.insertByName(name, model)
                        control = dialog.getControl(name)
                        control.setPosSize(x_, y_, width_, height_, POSSIZE)
                        for key, value in props.items():
                            try:
                                setattr(model, key, value)
                            except Exception:
                                pass
                        return control
                    except Exception:
                        return None
                add("label_wait", "FixedText", HORI_MARGIN, VERT_MARGIN,
                    WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT,
                    {"Label": "MIrAI rÃ©flÃ©chit...", "NoLabel": True,
                     "FontHeight": _UI["font_label"],
                     "TextColor": _UI["primary"],
                    })
                bg_y = VERT_MARGIN + LABEL_HEIGHT + VERT_SEP
                bg = add("edit_wait_bg", "Edit", HORI_MARGIN, bg_y,
                    WIDTH - HORI_MARGIN * 2, BG_HEIGHT,
                    {"Text": wait_buffer["text"], "MultiLine": True, "ReadOnly": True})
                if bg:
                    try:
                        bg.getModel().BackgroundColor = _UI["bg_accent"]
                        bg.getModel().TextColor = _UI["primary"]
                        bg.getModel().FontHeight = 7
                        bg.getModel().Border = 0
                    except Exception:
                        pass
                btn_cancel_y = bg_y + BG_HEIGHT + VERT_SEP
                CANCEL_BTN_WIDTH = 100
                btn_cancel_wait = add(
                    "btn_cancel_wait", "Button",
                    WIDTH // 2 - CANCEL_BTN_WIDTH // 2, btn_cancel_y,
                    CANCEL_BTN_WIDTH, BUTTON_HEIGHT,
                    {"Label": "Annuler"}
                )

                class CancelWaitListener(unohelper.Base, XActionListener):
                    def actionPerformed(self, event):
                        cancelled["value"] = True
                    def disposing(self, event):
                        return

                if btn_cancel_wait:
                    try:
                        btn_cancel_wait.addActionListener(CancelWaitListener())
                    except Exception:
                        pass

                frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
                window = frame.getContainerWindow() if frame else None
                toolkit = create("com.sun.star.awt.Toolkit")
                dialog.createPeer(toolkit, window)
                if window:
                    ps = window.getPosSize()
                    _x = ps.Width / 2 - WIDTH / 2 + int(ps.Width * 0.15)
                    _y = ps.Height / 2 - HEIGHT / 2
                    dialog.setPosSize(_x, _y, 0, 0, POS)
                dialog.setVisible(True)
                wait_dialog["dialog"] = dialog
                wait_dialog["bg"] = bg
                wait_dialog["toolkit"] = toolkit
                if bg:
                    try:
                        bg.getModel().Text = wait_buffer["text"]
                    except Exception:
                        pass
                try:
                    toolkit.processEventsToIdle()
                except Exception:
                    pass
                time.sleep(0.05)
            except Exception:
                pass

        def _update_wait(chunk_text):
            if not wait_dialog["bg"]:
                return
            try:
                wait_buffer["text"] += chunk_text
                if len(wait_buffer["text"]) > 1200:
                    wait_buffer["text"] = wait_buffer["text"][-1200:]
                wait_dialog["bg"].getModel().Text = wait_buffer["text"]
                # Auto-scroll to bottom
                try:
                    end_pos = len(wait_buffer["text"])
                    sel = uno.createUnoStruct("com.sun.star.awt.Selection", end_pos, end_pos)
                    wait_dialog["bg"].setSelection(sel)
                except Exception:
                    pass
                if wait_dialog.get("toolkit"):
                    wait_dialog["toolkit"].processEventsToIdle()
                time.sleep(0.01)
            except Exception:
                pass

        def _close_wait():
            try:
                if wait_dialog["dialog"]:
                    wait_dialog["dialog"].setVisible(False)
                    wait_dialog["dialog"].dispose()
            except Exception:
                pass

        try:
            path_settings = self.sm.createInstanceWithContext('com.sun.star.util.PathSettings', self.ctx)
            user_config_path = getattr(path_settings, "UserConfig")
            if user_config_path.startswith('file://'):
                user_config_path = str(uno.fileUrlToSystemPath(user_config_path))
            prompt_log_path = os.path.join(user_config_path, "prompt.txt")
            with open(prompt_log_path, "a", encoding="utf-8") as f:
                f.write(user_input.strip() + "\n")
                f.write("-" * 40 + "\n")
        except Exception:
            pass

        system_prompt = self.get_config(
            "edit_selection_system_prompt",
            "Tu es un Ã©diteur de texte. Tu dois appliquer les instructions sans poser de questions. Interdiction totale de poser une question, de demander des prÃ©cisions ou de commenter. Tu dois produire uniquement le texte modifiÃ©, sans prÃ©ambule, sans explication et sans guillemets. Ne rÃ©pÃ¨te pas les instructions."
        )
        api_type = str(self.get_config("api_type", "completions")).lower()

        # If selection is empty, insert at the current cursor position
        try:
            if text_range.getString() == "":
                model = self.ctx.ServiceManager.createInstanceWithContext(
                    "com.sun.star.frame.Desktop", self.ctx
                ).getCurrentComponent()
                controller = model.getCurrentController() if model else None
                view_cursor = controller.getViewCursor() if controller else None
                if view_cursor:
                    text_range = view_cursor
        except Exception:
            pass

        accumulated_text = ""
        stop_phrases = [
            "end of document",
            "end of the document",
            "[END]",
            "---END---"
        ]
        question_patterns = [
            "would you like",
            "do you want",
            "should i",
            "can i help",
            "what would you prefer",
            "could you clarify",
            "please specify",
            "here is",
            "here's",
            "i've made",
            "i have made",
            "voulez-vous",
            "souhaitez-vous",
            "aimeriez-vous",
            "prÃ©fÃ©rez-vous",
            "dois-je",
            "devrais-je",
            "puis-je",
            "est-ce que vous",
            "pouvez-vous prÃ©ciser",
            "pourriez-vous clarifier",
            "veuillez prÃ©ciser",
            "voici",
            "voilÃ ",
            "j'ai modifiÃ©",
            "j'ai changÃ©",
            "j'ai fait",
            "que souhaitez",
            "quelle version",
            "quel style"
        ]

        aborted = {"value": False}

        def append_text(chunk_text):
            nonlocal accumulated_text
            if cancelled["value"]:
                return
            accumulated_text += chunk_text
            _update_wait(chunk_text)
            lower_text = accumulated_text.lower()
            for pattern in question_patterns:
                if pattern in lower_text:
                    aborted["value"] = True
                    return
            for stop_phrase in stop_phrases:
                if stop_phrase.lower() in accumulated_text.lower():
                    pos = accumulated_text.lower().find(stop_phrase.lower())
                    accumulated_text = accumulated_text[:pos].rstrip()
                    return

        def _edit_segment(segment_text):
            prompt = """ORIGINAL VERSION:
""" + segment_text + """

INSTRUCTIONS: """ + user_input + """

IMPORTANT RULES:
- Do NOT ask any questions
- Do NOT add explanations or comments
- Do NOT include phrases like "Here is..." or "I've made..."
- Output ONLY the edited text directly
- Start immediately with the edited content
- Edit ONLY the ORIGINAL VERSION. Do not add any extra text.

EDITED VERSION:
"""
            max_tokens = len(segment_text) + self.get_config("edit_selection_max_new_tokens", 15000)
            request = self.make_api_request(prompt, system_prompt, max_tokens, api_type=api_type)
            return request

        try:
            text_obj = text_range.getText()
            start = text_range.getStart()
            end = text_range.getEnd()
            old_len = len(original_text)
            base_char_style = ""
            base_para_style = ""
            try:
                base_char_style = text_range.getPropertyValue("CharStyleName")
            except Exception:
                pass
            try:
                base_para_style = text_range.getPropertyValue("ParaStyleName")
            except Exception:
                pass

            # Edit selection as a single block (no segmentation)
            # Retry once on empty result (handles 403 after fresh enrollment â€”
            # first attempt fails, we force a blocking config refresh to sync
            # the LLM token from the relay, then retry).
            _show_wait()
            for _attempt in range(2):
                accumulated_text = ""
                aborted["value"] = False
                request = _edit_segment(original_text)
                self.stream_request(request, api_type, append_text)
                if accumulated_text.strip() or cancelled["value"] or aborted["value"]:
                    break
                if _attempt == 0:
                    log_to_file("[edit] empty result on first attempt, forcing config refresh")
                    try:
                        self._fetch_config(force=True)
                    except Exception:
                        pass
                    # Verify token is now available â€” read directly from disk
                    try:
                        _cfg_path = os.path.join(self._get_user_config_dir(), "config.json")
                        with open(_cfg_path, "r", encoding="utf-8") as _f:
                            _disk = json.load(_f)
                        token_check = str(_disk.get("llm_api_tokens", "") or "").strip()
                    except Exception:
                        token_check = str(self._get_config_from_file("llm_api_tokens", "") or "").strip()
                    log_to_file(f"[edit] after refresh: llm_api_tokens={'present' if token_check else 'still empty'}")
                    if not token_check:
                        break  # no point retrying without a token
            _close_wait()
            if cancelled["value"]:
                return
            if aborted["value"]:
                self._show_message(
                    "Modification",
                    "Le modÃ¨le a tentÃ© de poser une question. Reformulez la demande de maniÃ¨re plus directive."
                )
                return
            # Strip think/reasoning blocks (e.g. deepseek-r1)
            import re as _re
            accumulated_text = _re.sub(r"<think>.*?</think>", "", accumulated_text, flags=_re.DOTALL | _re.IGNORECASE)
            accumulated_text = _re.sub(r"^.*?</think>", "", accumulated_text, flags=_re.DOTALL | _re.IGNORECASE)
            accumulated_text = _re.sub(r"<think>.*$", "", accumulated_text, flags=_re.DOTALL | _re.IGNORECASE)
            accumulated_text = accumulated_text.strip()

            if not accumulated_text.strip():
                self._show_message(
                    "Modification",
                    "Aucune rÃ©ponse reÃ§ue du modÃ¨le. VÃ©rifiez le token et rÃ©essayez."
                )
                return

            new_len = len(accumulated_text)

            log_to_file(f"EditSelection insert: old_len={old_len} new_len={new_len} segments=1")
            # Delete original selection (if any)
            delete_cursor = text_obj.createTextCursorByRange(start)
            delete_cursor.gotoRange(end, True)
            delete_cursor.setString("")
            insert_point = delete_cursor.getStart()

            # Insert new text at cursor position
            insert_cursor = text_obj.createTextCursorByRange(insert_point)
            if original_text == "":
                try:
                    insert_cursor.setPropertyValue("CharStyleName", "Default")
                except Exception:
                    pass
                try:
                    insert_cursor.setPropertyValue("ParaStyleName", "Standard")
                except Exception:
                    pass
            text_obj.insertString(insert_cursor, accumulated_text, False)
            log_to_file("EditSelection insert: done")

            # Reapply base styles to the whole inserted block
            if old_len > 0 and new_len > 0:
                try:
                    style_cursor = text_obj.createTextCursorByRange(insert_point)
                    style_cursor.goRight(new_len, True)
                    if base_char_style:
                        style_cursor.setPropertyValue("CharStyleName", base_char_style)
                    if base_para_style:
                        style_cursor.setPropertyValue("ParaStyleName", base_para_style)
                except Exception:
                    pass

            # Reselect inserted text
            try:
                model = self.ctx.ServiceManager.createInstanceWithContext(
                    "com.sun.star.frame.Desktop", self.ctx
                ).getCurrentComponent()
                controller = model.getCurrentController() if model else None
                if controller:
                    sel_cursor = text_obj.createTextCursorByRange(insert_point)
                    sel_cursor.goRight(new_len, True)
                    controller.select(sel_cursor)
            except Exception:
                pass
        except Exception as e:
            log_to_file(f"EditSelection insert failed: {str(e)}")

    def _show_about_dialog(self):
        """Show the About dialog with version, icon, description and update check."""
        from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE

        WIDTH = 420
        BTN_HEIGHT = 26
        HORI_MARGIN = 20
        VERT_MARGIN = 16
        CHANGELOG_HEIGHT = 110
        HEIGHT = 430

        ctx = uno.getComponentContext()
        def create(name):
            return ctx.getServiceManager().createInstanceWithContext(name, ctx)

        dialog = create("com.sun.star.awt.UnoControlDialog")
        dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
        dialog.setModel(dialog_model)
        dialog.setVisible(False)
        dialog.setTitle("Ã€ propos de l'IA'ssistant MIrAI")
        dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)
        try:
            dialog_model.BackgroundColor = _UI["bg"]
        except Exception:
            pass

        def add(name, type_, x_, y_, width_, height_, props):
            try:
                m = dialog_model.createInstance("com.sun.star.awt.UnoControl" + type_ + "Model")
                dialog_model.insertByName(name, m)
                control = dialog.getControl(name)
                control.setPosSize(x_, y_, width_, height_, POSSIZE)
                for key, value in props.items():
                    try:
                        setattr(m, key, value)
                    except Exception:
                        pass
                return control
            except Exception:
                return None

        y = VERT_MARGIN

        # Logo â€” search in multiple locations
        logo_url = ""
        _candidates = [
            # Installed extension: entrypoint.py is at .../mirai.oxt/src/mirai/entrypoint.py
            # logo is at .../mirai.oxt/assets/logo.png
            os.path.join(_MIRAI_DIR, "..", "..", "assets", "logo.png"),
            # Dev: from src/mirai/ â†’ oxt/assets/
            os.path.join(_MIRAI_DIR, "..", "..", "oxt", "assets", "logo.png"),
        ]
        for _lp in _candidates:
            _lp = os.path.normpath(_lp)
            if os.path.exists(_lp):
                logo_url = uno.systemPathToFileUrl(_lp)
                break

        LOGO_SIZE = 64
        if logo_url:
            add("about_logo", "ImageControl",
                WIDTH // 2 - LOGO_SIZE // 2, y, LOGO_SIZE, LOGO_SIZE,
                {"ImageURL": logo_url, "Border": 0, "ScaleImage": True})
            y += LOGO_SIZE + 10
        else:
            y += 10  # small spacing if no logo

        # Title
        add("about_title", "FixedText",
            HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, 22,
            {"Label": "MIrAI â€” IA'ssistant LibreOffice",
             "FontHeight": 16, "FontWeight": 200,
             "TextColor": _UI["primary"], "Align": 1})
        y += 26

        # Version
        version = self._get_extension_version() or "0.1.0"
        add("about_version", "FixedText",
            HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, 16,
            {"Label": f"Version {version}",
             "FontHeight": _UI["font_label"],
             "TextColor": _UI["text_secondary"], "Align": 1})
        y += 22

        # Separator
        add("about_sep1", "FixedLine",
            HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, 6, {})
        y += 12

        # Description (non-editable label, smaller text, white bg)
        desc_line1 = (
            "Extension LibreOffice intÃ©grant un assistant IA dans Writer et Calc. "
            "SÃ©lectionnez du texte et utilisez le menu MIrAI pour gÃ©nÃ©rer, modifier, "
            "rÃ©sumer, reformuler ou ajuster la longueur de vos documents."
        )
        add("about_desc1", "FixedText",
            HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, 30,
            {"Label": desc_line1, "NoLabel": True, "MultiLine": True,
             "FontHeight": _UI["font_small"],
             "TextColor": _UI["text_secondary"]})
        y += 32
        add("about_desc2", "FixedText",
            HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, 12,
            {"Label": "Programme MIrAI â€” MinistÃ¨re de l'IntÃ©rieur", "NoLabel": True,
             "FontHeight": 7, "FontSlant": 2,
             "TextColor": _UI["text_light"]})
        y += 18

        # Separator
        add("about_sep2", "FixedLine",
            HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, 6, {})
        y += 12

        # Changelog title
        add("about_changelog_title", "FixedText",
            HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, 16,
            {"Label": "Derniers ajouts",
             "FontHeight": _UI["font_section"], "FontWeight": 150,
             "TextColor": _UI["primary"]})
        y += 20

        changelog = (
            "â€¢ Ajuster la longueur â€” mini-dialogue âˆ’ / + pour rÃ©duire ou dÃ©velopper\n"
            "â€¢ Suggestions IA contextuelles dans le dialogue d'Ã©dition\n"
            "â€¢ Analyse de plage Calc avec nettoyage markdown\n"
            "â€¢ DÃ©ploiement automatisÃ© avec rollout progressif\n"
            "â€¢ Notice utilisateur double persona (novice / expert)\n"
            "â€¢ Filtrage robuste du raisonnement LLM (blocs <think>)"
        )
        add("about_changelog", "Edit",
            HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, CHANGELOG_HEIGHT,
            {"Text": changelog, "MultiLine": True, "ReadOnly": True,
             "BackgroundColor": _UI["bg_section"],
             "FontHeight": _UI["font_small"],
             "TextColor": _UI["text_light"],
             "Border": 1, "BorderColor": _UI["border"],
             "VScroll": True})
        y += CHANGELOG_HEIGHT + 10

        # Buttons pinned at bottom
        BTN_WIDTH = 140
        btn_y = HEIGHT - VERT_MARGIN - BTN_HEIGHT - 18

        # Check updates button
        _mascot_path = os.path.join(_MIRAI_DIR, "icons", "mascot16.png")
        btn_update_props = {
            "Label": "  Mises Ã  jour",
            "FontHeight": _UI["font_small"],
            "FontWeight": 150,
            "TextColor": _UI["btn_primary_fg"],
            "BackgroundColor": _UI["btn_primary_bg"],
        }
        if os.path.exists(_mascot_path):
            btn_update_props["ImageURL"] = uno.systemPathToFileUrl(_mascot_path)
            btn_update_props["ImagePosition"] = 0
            btn_update_props["ImageAlign"] = 0

        btn_update = add("about_btn_update", "Button",
            HORI_MARGIN, btn_y, BTN_WIDTH, BTN_HEIGHT, btn_update_props)

        # Close button
        btn_close = add("about_btn_close", "Button",
            WIDTH - HORI_MARGIN - BTN_WIDTH, btn_y, BTN_WIDTH, BTN_HEIGHT,
            {"Label": "Fermer",
             "FontHeight": _UI["font_small"],
             "TextColor": _UI["text_secondary"],
             "BackgroundColor": _UI["bg_section"]})

        # Status label for update check
        update_status = add("about_update_status", "FixedText",
            HORI_MARGIN, btn_y + BTN_HEIGHT + 4, WIDTH - HORI_MARGIN * 2, 14,
            {"Label": "", "NoLabel": True,
             "FontHeight": 7,
             "TextColor": _UI["text_secondary"], "Align": 1})

        about_self = self

        class AboutActionListener(unohelper.Base, XActionListener):
            def actionPerformed(self, event):
                source = getattr(event, "Source", None)
                if source == btn_close:
                    try:
                        dialog.setVisible(False)
                        dialog.dispose()
                    except Exception:
                        pass
                elif source == btn_update:
                    if update_status:
                        try:
                            update_status.getModel().Label = "VÃ©rification en cours..."
                            update_status.getModel().TextColor = _UI["primary"]
                        except Exception:
                            pass
                    def _check_update_bg():
                        try:
                            config_data = about_self._fetch_config(force=True)
                            update_dir = None
                            if isinstance(config_data, dict):
                                update_dir = config_data.get("update")
                            if not update_status:
                                return
                            if isinstance(update_dir, dict) and update_dir.get("action") in ("update", "rollback"):
                                target = update_dir.get("target_version", "?")
                                update_status.getModel().Label = f"Version {target} disponible. Mise Ã  jour lancÃ©e..."
                                update_status.getModel().TextColor = _UI["info"]
                                # Wait for update to finish (max 60s)
                                for _ in range(120):
                                    time.sleep(0.5)
                                    if not type(self)._update_in_progress_cls:
                                        break
                                if type(self)._update_in_progress_cls:
                                    update_status.getModel().Label = f"TÃ©lÃ©chargement de la v{target} en cours..."
                                    update_status.getModel().TextColor = _UI["info"]
                                else:
                                    new_ver = about_self._get_extension_version() or "?"
                                    if new_ver == target:
                                        update_status.getModel().Label = f"v{target} installÃ©e. RedÃ©marrez LibreOffice."
                                        update_status.getModel().TextColor = _UI["success"]
                                    else:
                                        update_status.getModel().Label = f"Ã‰chec du tÃ©lÃ©chargement de la v{target}."
                                        update_status.getModel().TextColor = _UI["error"]
                            else:
                                current = about_self._get_extension_version() or "?"
                                update_status.getModel().Label = f"Version {current} â€” Ã  jour."
                                update_status.getModel().TextColor = _UI["success"]
                        except Exception as e:
                            if update_status:
                                try:
                                    update_status.getModel().Label = f"Erreur : {str(e)[:50]}"
                                    update_status.getModel().TextColor = _UI["error"]
                                except Exception:
                                    pass
                    threading.Thread(target=_check_update_bg, daemon=True).start()
            def disposing(self, event):
                return

        listener = AboutActionListener()
        if btn_update:
            try:
                btn_update.addActionListener(listener)
            except Exception:
                pass
        if btn_close:
            try:
                btn_close.addActionListener(listener)
            except Exception:
                pass

        # Rollover effects
        if btn_update:
            class _UpdateRollover(unohelper.Base, XMouseListener):
                def mousePressed(self, e): return
                def mouseReleased(self, e): return
                def mouseEntered(self, e):
                    try: btn_update.getModel().BackgroundColor = _UI["primary_hover"]
                    except: pass
                def mouseExited(self, e):
                    try: btn_update.getModel().BackgroundColor = _UI["btn_primary_bg"]
                    except: pass
                def disposing(self, e): return
            try:
                btn_update.addMouseListener(_UpdateRollover())
            except Exception:
                pass

        # Window close
        class AboutTopWindowListener(unohelper.Base, XTopWindowListener):
            def windowClosing(self, e):
                try:
                    dialog.setVisible(False)
                    dialog.dispose()
                except: pass
            def windowOpened(self, e): return
            def windowClosed(self, e): return
            def windowMinimized(self, e): return
            def windowNormalized(self, e): return
            def windowActivated(self, e): return
            def windowDeactivated(self, e): return
            def disposing(self, e): return

        # Position and show
        frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dialog.createPeer(create("com.sun.star.awt.Toolkit"), window)
        if window:
            ps = window.getPosSize()
            dialog.setPosSize(ps.Width // 2 - WIDTH // 2, ps.Height // 2 - HEIGHT // 2, 0, 0, POS)

        try:
            peer = dialog.getPeer()
            if peer:
                peer.addTopWindowListener(AboutTopWindowListener())
        except Exception:
            pass

        dialog.setVisible(True)

    def _show_resize_dialog(self, text, text_range, controller=None, model=None):
        """Mini floating dialog with âˆ’ / + buttons to shrink or expand selected text."""
        # Singleton: reuse if already open
        if self._resize_dialog:
            try:
                self._resize_dialog.setVisible(True)
                return
            except Exception:
                self._resize_dialog = None

        from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE

        WIDTH = 320
        HORI_MARGIN = 14
        VERT_MARGIN = 12
        BTN_SIZE = 50
        BTN_GAP = 20
        LABEL_HEIGHT = 20
        PREVIEW_HEIGHT = 80
        HEIGHT = VERT_MARGIN * 2 + LABEL_HEIGHT + 8 + BTN_SIZE + 8 + PREVIEW_HEIGHT

        ctx = uno.getComponentContext()
        def create(name):
            return ctx.getServiceManager().createInstanceWithContext(name, ctx)

        dialog = create("com.sun.star.awt.UnoControlDialog")
        dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
        dialog.setModel(dialog_model)
        dialog.setVisible(False)
        dialog.setTitle("MIrAI â€” Ajuster la longueur")
        dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)
        try:
            dialog_model.BackgroundColor = _UI["bg"]
        except Exception:
            pass
        try:
            dialog_model.Sizeable = False
        except Exception:
            pass
        try:
            dialog_model.Closeable = True
        except Exception:
            pass

        def add(name, type_, x_, y_, width_, height_, props):
            try:
                m = dialog_model.createInstance("com.sun.star.awt.UnoControl" + type_ + "Model")
                dialog_model.insertByName(name, m)
                control = dialog.getControl(name)
                control.setPosSize(x_, y_, width_, height_, POSSIZE)
                for key, value in props.items():
                    try:
                        setattr(m, key, value)
                    except Exception:
                        pass
                return control
            except Exception:
                return None

        # Status label
        status_label = add(
            "resize_status", "FixedText",
            HORI_MARGIN, VERT_MARGIN,
            WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT,
            {"Label": "SÃ©lectionnez du texte puis cliquez âˆ’ ou +",
             "NoLabel": True,
             "FontHeight": _UI["font_small"],
             "TextColor": _UI["text_secondary"],
             "Align": 1,
            }
        )

        # âˆ’ button (reduce)
        btn_y = VERT_MARGIN + LABEL_HEIGHT + 8
        center_x = WIDTH // 2
        btn_minus = add(
            "btn_resize_minus", "Button",
            center_x - BTN_SIZE - BTN_GAP // 2, btn_y,
            BTN_SIZE, BTN_SIZE,
            {"Label": "âˆ’",
             "FontHeight": 22,
             "FontWeight": 200,
             "TextColor": _UI["btn_primary_fg"],
             "BackgroundColor": _UI["btn_primary_bg"],
            }
        )
        # + button (expand)
        btn_plus = add(
            "btn_resize_plus", "Button",
            center_x + BTN_GAP // 2, btn_y,
            BTN_SIZE, BTN_SIZE,
            {"Label": "+",
             "FontHeight": 22,
             "FontWeight": 200,
             "TextColor": _UI["btn_primary_fg"],
             "BackgroundColor": _UI["btn_primary_bg"],
            }
        )

        # Preview area â€” shows streaming LLM output (including reasoning)
        preview_y = btn_y + BTN_SIZE + 8
        preview_control = add(
            "resize_preview", "Edit",
            HORI_MARGIN, preview_y,
            WIDTH - HORI_MARGIN * 2, PREVIEW_HEIGHT,
            {"Text": "", "MultiLine": True, "ReadOnly": True, "VScroll": True,
             "BackgroundColor": _UI["bg_section"],
             "FontHeight": 7,
             "TextColor": _UI["text_secondary"],
             "Border": 1,
             "BorderColor": _UI["border"],
            }
        )

        resize_self = self

        def _get_current_selection():
            """Grab the live selection from the document."""
            try:
                desktop = resize_self.ctx.ServiceManager.createInstanceWithContext(
                    "com.sun.star.frame.Desktop", resize_self.ctx)
                doc = desktop.getCurrentComponent()
                if doc and hasattr(doc, "Text"):
                    sel = doc.CurrentController.getSelection()
                    if sel and sel.getCount() > 0:
                        return doc.Text, sel.getByIndex(0), doc.CurrentController, doc
            except Exception:
                pass
            return text, text_range, controller, model

        def _do_resize(direction):
            """Run the resize LLM call. direction: 'reduce' or 'expand'."""
            txt, rng, ctrl, mdl = _get_current_selection()
            original = rng.getString()
            if not original or len(original.strip()) < 5:
                if status_label:
                    try:
                        status_label.getModel().Label = "SÃ©lectionnez du texte Ã  ajuster."
                        status_label.getModel().TextColor = _UI["warning"]
                    except Exception:
                        pass
                return

            # Update status label
            if status_label:
                try:
                    label = "Mirai rÃ©duit..." if direction == "reduce" else "Mirai dÃ©veloppe..."
                    status_label.getModel().Label = label
                    status_label.getModel().TextColor = _UI["primary"]
                except Exception:
                    pass

            word_count = len(original.split())

            if direction == "reduce":
                target_words = max(5, int(word_count * 0.65))
                system = (
                    "Tu DOIS rÃ©pondre dans la MÃŠME LANGUE que le texte fourni. "
                    "Si le texte est en franÃ§ais, rÃ©ponds en franÃ§ais. "
                    "Si le texte est en anglais, rÃ©ponds en anglais.\n"
                    "Tu es un rÃ©dacteur professionnel. Tu raccourcis le texte fourni "
                    "en conservant le sens, le ton et les informations essentielles. "
                    f"Le texte original fait {word_count} mots. "
                    f"Tu DOIS produire un texte de {target_words} mots MAXIMUM. "
                    "Produis UNIQUEMENT le texte raccourci, "
                    "sans introduction, sans explication, sans commentaire, sans guillemets."
                )
                prompt = (
                    f"Raccourcis ce texte Ã  {target_words} mots maximum "
                    f"(actuellement {word_count} mots) :\n\n"
                    f"{original}\n\n"
                    f"TEXTE RACCOURCI ({target_words} mots max) :"
                )
            else:
                target_words = int(word_count * 1.4)
                system = (
                    "Tu DOIS rÃ©pondre dans la MÃŠME LANGUE que le texte fourni. "
                    "Si le texte est en franÃ§ais, rÃ©ponds en franÃ§ais. "
                    "Si le texte est en anglais, rÃ©ponds en anglais.\n"
                    "Tu es un rÃ©dacteur professionnel. Tu dÃ©veloppes le texte fourni "
                    "en ajoutant des dÃ©tails, des prÃ©cisions ou des formulations plus "
                    "riches tout en conservant le sens et le ton. "
                    f"Le texte original fait {word_count} mots. "
                    f"Tu DOIS produire un texte d'environ {target_words} mots. "
                    "Produis UNIQUEMENT le texte dÃ©veloppÃ©, "
                    "sans introduction, sans explication, sans commentaire, sans guillemets."
                )
                prompt = (
                    f"DÃ©veloppe ce texte Ã  environ {target_words} mots "
                    f"(actuellement {word_count} mots) :\n\n"
                    f"{original}\n\n"
                    f"TEXTE DÃ‰VELOPPÃ‰ (~{target_words} mots) :"
                )

            try:
                api_type = str(resize_self.get_config("api_type", "completions")).lower()
                max_tokens = int(resize_self.get_config("edit_selection_max_new_tokens", 15000))
                request = resize_self.make_api_request(prompt, system, max_tokens, api_type=api_type)
                accumulated = []
                in_think = [False]  # track whether we're inside a <think> block
                # Clear preview
                if preview_control:
                    try:
                        preview_control.getModel().Text = ""
                    except Exception:
                        pass
                def _collect(chunk):
                    accumulated.append(chunk)
                    full = "".join(accumulated)
                    # Detect <think> opening
                    if not in_think[0] and "<think>" in full.lower():
                        in_think[0] = True
                    # Detect </think> closing
                    if in_think[0] and "</think>" in full.lower():
                        in_think[0] = False
                    # Show raw stream in preview (including think for transparency)
                    if preview_control:
                        try:
                            preview_control.getModel().Text = full
                            # Auto-scroll to bottom
                            sel = uno.createUnoStruct("com.sun.star.awt.Selection")
                            sel.Min = len(full)
                            sel.Max = len(full)
                            preview_control.setSelection(sel)
                        except Exception:
                            pass
                resize_self.stream_request(request, api_type, _collect)
                raw = "".join(accumulated).strip()
                # Strip think/reasoning blocks before applying to document
                import re as _re
                # 1. Remove complete <think>â€¦</think> blocks
                raw = _re.sub(r"<think>.*?</think>", "", raw, flags=_re.DOTALL | _re.IGNORECASE)
                # 2. Remove everything up to and including a dangling </think>
                raw = _re.sub(r"^.*?</think>", "", raw, flags=_re.DOTALL | _re.IGNORECASE)
                # 3. Remove a trailing unclosed <think>â€¦ block
                raw = _re.sub(r"<think>.*$", "", raw, flags=_re.DOTALL | _re.IGNORECASE)
                raw = raw.strip()
                log_to_file(f"ResizeSelection cleaned result ({len(raw)} chars): {raw[:200]!r}")

                # Show cleaned result in preview
                if preview_control:
                    try:
                        preview_control.getModel().Text = raw
                    except Exception:
                        pass

                if not raw:
                    if status_label:
                        try:
                            status_label.getModel().Label = "Aucun rÃ©sultat. RÃ©essayez."
                            status_label.getModel().TextColor = _UI["warning"]
                        except Exception:
                            pass
                    return

                # Replace the selection in-place with undo grouping
                undo_label = "RÃ©duire" if direction == "reduce" else "DÃ©velopper"
                mgr = None
                try:
                    mgr = mdl.getUndoManager()
                    mgr.enterUndoContext(undo_label)
                except Exception:
                    mgr = None
                try:
                    rng.setString(raw)
                    if ctrl:
                        try:
                            # Select the newly inserted text so user can resize again
                            ctrl.select(rng)
                        except Exception:
                            pass
                finally:
                    if mgr:
                        try:
                            mgr.leaveUndoContext()
                        except Exception:
                            pass

                new_word_count = len(raw.split())
                delta = new_word_count - word_count
                sign = "+" if delta > 0 else ""
                if status_label:
                    try:
                        status_label.getModel().Label = f"OK ({new_word_count} mots, {sign}{delta}). Ctrl+Z pour annuler."
                        status_label.getModel().TextColor = _UI["success"]
                    except Exception:
                        pass
            except Exception as e:
                log_to_file(f"ResizeSelection failed: {str(e)}")
                if status_label:
                    try:
                        status_label.getModel().Label = f"Erreur : {str(e)[:60]}"
                        status_label.getModel().TextColor = _UI["error"]
                    except Exception:
                        pass

        class ResizeActionListener(unohelper.Base, XActionListener):
            def actionPerformed(self, event):
                source = getattr(event, "Source", None)
                if source == btn_minus:
                    _do_resize("reduce")
                elif source == btn_plus:
                    _do_resize("expand")
            def disposing(self, event):
                return

        listener = ResizeActionListener()
        if btn_minus:
            try:
                btn_minus.addActionListener(listener)
            except Exception:
                pass
        if btn_plus:
            try:
                btn_plus.addActionListener(listener)
            except Exception:
                pass

        # Rollover effects
        def _add_btn_rollover(control):
            if not control:
                return
            class _Rollover(unohelper.Base, XMouseListener):
                def mousePressed(self, event):
                    return
                def mouseReleased(self, event):
                    return
                def mouseEntered(self, event):
                    try:
                        control.getModel().BackgroundColor = _UI["primary_hover"]
                    except Exception:
                        pass
                def mouseExited(self, event):
                    try:
                        control.getModel().BackgroundColor = _UI["btn_primary_bg"]
                    except Exception:
                        pass
                def disposing(self, event):
                    return
            try:
                control.addMouseListener(_Rollover())
            except Exception:
                pass

        _add_btn_rollover(btn_minus)
        _add_btn_rollover(btn_plus)

        # Window close handler
        class ResizeWindowListener(unohelper.Base, XTopWindowListener):
            def __init__(self, outer):
                self.outer = outer
            def windowClosing(self, event):
                try:
                    dialog.setVisible(False)
                    dialog.dispose()
                except Exception:
                    pass
                self.outer._resize_dialog = None
            def windowOpened(self, event):
                return
            def windowClosed(self, event):
                return
            def windowMinimized(self, event):
                return
            def windowNormalized(self, event):
                return
            def windowActivated(self, event):
                return
            def windowDeactivated(self, event):
                return
            def disposing(self, event):
                return

        # Position and show
        frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dialog.createPeer(create("com.sun.star.awt.Toolkit"), window)
        if window:
            ps = window.getPosSize()
            _x = ps.Width - WIDTH - 40
            _y = ps.Height // 2 - HEIGHT // 2
            dialog.setPosSize(_x, _y, 0, 0, POS)

        try:
            peer = dialog.getPeer()
            if peer:
                peer.addTopWindowListener(ResizeWindowListener(self))
        except Exception:
            pass

        dialog.setVisible(True)
        self._resize_dialog = dialog

    def _show_edit_selection_dialog(self, text, text_range):
        if self._edit_dialog:
            try:
                self._edit_dialog.setVisible(True)
            except Exception:
                pass
            return

        current_selection = {"range": text_range}

        WIDTH = 740
        HORI_MARGIN = 14
        VERT_MARGIN = 12
        BUTTON_WIDTH = 140
        BUTTON_HEIGHT = 30
        HORI_SEP = 10
        VERT_SEP = 8
        LABEL_HEIGHT = 22
        EDIT_HEIGHT = 120
        SUGGEST_LABEL_HEIGHT = 18
        SUGGEST_LIST_HEIGHT = 120
        SUGGEST_BTN_WIDTH = int((WIDTH - HORI_MARGIN * 2 - HORI_SEP) / 2)
        HEIGHT = (
            VERT_MARGIN * 2
            + LABEL_HEIGHT + VERT_SEP
            + EDIT_HEIGHT + VERT_SEP
            + BUTTON_HEIGHT + VERT_SEP
            + SUGGEST_LABEL_HEIGHT + VERT_SEP
            + SUGGEST_LIST_HEIGHT + VERT_SEP
            + BUTTON_HEIGHT
        )

        from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
        ctx = uno.getComponentContext()
        def create(name):
            return ctx.getServiceManager().createInstanceWithContext(name, ctx)

        dialog = create("com.sun.star.awt.UnoControlDialog")
        dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
        dialog.setModel(dialog_model)
        dialog.setVisible(False)
        dialog.setTitle("MIrAI â€” Modifier la sÃ©lection")
        dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)
        try:
            dialog_model.BackgroundColor = _UI["bg"]
        except Exception:
            pass
        try:
            dialog_model.AlwaysOnTop = True
        except Exception:
            pass
        try:
            dialog_model.Sizeable = True
        except Exception:
            pass
        try:
            dialog_model.Closeable = True
        except Exception:
            pass

        def add(name, type, x_, y_, width_, height_, props):
            try:
                model = dialog_model.createInstance("com.sun.star.awt.UnoControl" + type + "Model")
            except Exception as e:
                log_to_file(f"Dialog control type unsupported: name={name} type={type} error={str(e)}")
                return None
            try:
                dialog_model.insertByName(name, model)
            except Exception as e:
                log_to_file(f"Dialog insert failed: name={name} type={type} error={str(e)}")
                return None
            control = dialog.getControl(name)
            try:
                control.setPosSize(x_, y_, width_, height_, POSSIZE)
            except Exception as e:
                log_to_file(f"Dialog size failed: name={name} type={type} error={str(e)}")
            for key, value in props.items():
                try:
                    setattr(model, key, value)
                except Exception as e:
                    log_to_file(f"Dialog prop unsupported: control={name} type={type} prop={key} error={str(e)}")
            return control

        def _refresh_selection_range():
            try:
                desktop = self.ctx.ServiceManager.createInstanceWithContext(
                    "com.sun.star.frame.Desktop", self.ctx)
                model = desktop.getCurrentComponent()
                if model is None or not hasattr(model, "Text"):
                    return
                selection = model.CurrentController.getSelection()
                if selection and selection.getCount() > 0:
                    current_selection["range"] = selection.getByIndex(0)
            except Exception:
                pass

        def _has_multiple_styles():
            try:
                selected = current_selection["range"].getString()
            except Exception:
                return False
            if not selected:
                return False
            try:
                text_obj = current_selection["range"].getText()
                cursor = text_obj.createTextCursorByRange(current_selection["range"].getStart())
                cursor.goRight(1, True)
                try:
                    base_char = cursor.getPropertyValue("CharStyleName")
                except Exception:
                    base_char = ""
                cursor.collapseToEnd()
                max_scan = min(len(selected), 2000)
                for _ in range(max_scan):
                    cursor.goRight(1, True)
                    try:
                        char_style = cursor.getPropertyValue("CharStyleName")
                    except Exception:
                        char_style = base_char
                    cursor.collapseToEnd()
                    if char_style != base_char:
                        return True
            except Exception:
                return False
            return False

        def _selection_info():
            _refresh_selection_range()
            try:
                selected = current_selection["range"].getString()
            except Exception:
                selected = ""
            if not selected:
                return "SÃ©lectionner une portion de texte Ã  modifier... ou placer le curseur Ã  l'emplacement oÃ¹ vous souhaitez insÃ©rer le nouveau texte"
            snippet = " ".join(selected.split())
            max_len = 90
            if len(snippet) > max_len:
                head_len = (max_len - 9) // 2
                tail_len = max_len - 9 - head_len
                head = snippet[:head_len].rsplit(" ", 1)[0] or snippet[:head_len]
                tail = snippet[-tail_len:].split(" ", 1)[-1] or snippet[-tail_len:]
                snippet = head.rstrip() + " ... ... ... " + tail.lstrip()
            warning = " âš  plusieurs styles fusionnÃ©s" if _has_multiple_styles() else ""
            return f"SÃ©lection {snippet}{warning}"

        PROMPT_BTN_WIDTH = 150
        label_max_width = WIDTH - HORI_MARGIN * 2 - PROMPT_BTN_WIDTH - HORI_SEP
        add("label_edit", "FixedText", HORI_MARGIN, VERT_MARGIN, label_max_width, LABEL_HEIGHT, {
            "Label": "Editer avec l'IA", "NoLabel": True,
            "FontHeight": _UI["font_section"],
            "TextColor": _UI["primary"],
            "FontWeight": 150,
        })
        OFFSET_BELOW = 20
        selection_width = label_max_width
        label_selection_control = add(
            "label_selection_info",
            "FixedText",
            HORI_MARGIN,
            VERT_MARGIN + LABEL_HEIGHT - 6 + OFFSET_BELOW,
            selection_width,
            SUGGEST_LABEL_HEIGHT,
            {"Label": _selection_info(), "NoLabel": True,
             "FontHeight": _UI["font_small"],
             "TextColor": _UI["text_light"]}
        )
        if label_selection_control:
            try:
                if _has_multiple_styles():
                    label_selection_control.getModel().TextColor = _UI["warning"]
                else:
                    label_selection_control.getModel().TextColor = _UI["text_light"]
            except Exception:
                pass
        edit_control = add("edit_prompt", "Edit", HORI_MARGIN, VERT_MARGIN + LABEL_HEIGHT + VERT_SEP + OFFSET_BELOW,
            WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {
                "Text": "", "MultiLine": True,
                "BackgroundColor": _UI["bg_input"],
                "FontHeight": _UI["font_label"],
            })
        if edit_control:
            try:
                edit_control.getModel().BackgroundColor = _UI["bg_section"]
            except Exception:
                pass

        send_y = VERT_MARGIN + LABEL_HEIGHT + VERT_SEP + OFFSET_BELOW + EDIT_HEIGHT + VERT_SEP

        # Mascot icon paths (shared by buttons)
        _mascot_path = os.path.join(_MIRAI_DIR, "icons", "mascot16.png")
        _mascot_hover_path = os.path.join(_MIRAI_DIR, "icons", "mascot16_hover.png")
        _mascot_url = ""
        _mascot_hover_url = ""
        try:
            if os.path.exists(_mascot_path):
                _mascot_url = uno.systemPathToFileUrl(_mascot_path)
            if os.path.exists(_mascot_hover_path):
                _mascot_hover_url = uno.systemPathToFileUrl(_mascot_hover_path)
        except Exception:
            pass

        def _add_rollover(control, normal_bg, hover_bg, icon_url="", icon_hover_url=""):
            """Attach a mouse listener for rollover effect on a button."""
            if not control:
                return
            class _RolloverListener(unohelper.Base, XMouseListener):
                def mousePressed(self, event):
                    return
                def mouseReleased(self, event):
                    return
                def mouseEntered(self, event):
                    try:
                        m = control.getModel()
                        m.BackgroundColor = hover_bg
                        m.FontWeight = 200
                        if icon_hover_url:
                            m.ImageURL = icon_hover_url
                    except Exception:
                        pass
                def mouseExited(self, event):
                    try:
                        m = control.getModel()
                        m.BackgroundColor = normal_bg
                        m.FontWeight = 150
                        if icon_url:
                            m.ImageURL = icon_url
                    except Exception:
                        pass
                def disposing(self, event):
                    return
            try:
                control.addMouseListener(_RolloverListener())
            except Exception:
                pass

        # Send button with mascot icon
        send_btn_props = {
            "Label": "  Envoyer",
            "FontHeight": _UI["font_label"],
            "FontWeight": 150,
            "TextColor": _UI["btn_primary_fg"],
            "BackgroundColor": _UI["btn_primary_bg"],
        }
        if _mascot_url:
            send_btn_props["ImageURL"] = _mascot_url
            send_btn_props["ImagePosition"] = 0
            send_btn_props["ImageAlign"] = 0
        btn_send = add(
            "btn_send",
            "Button",
            WIDTH - HORI_MARGIN - BUTTON_WIDTH,
            send_y,
            BUTTON_WIDTH,
            BUTTON_HEIGHT + 4,
            send_btn_props,
        )
        _add_rollover(btn_send, _UI["btn_primary_bg"], _UI["primary_hover"],
                       _mascot_url, _mascot_hover_url)

        suggest_y = send_y + BUTTON_HEIGHT + VERT_SEP + 4
        add(
            "line_suggestions",
            "FixedLine",
            HORI_MARGIN,
            suggest_y - (VERT_SEP // 2),
            WIDTH - HORI_MARGIN * 2,
            6,
            {}
        )
        label_suggestions_control = add(
            "label_suggestions",
            "FixedText",
            HORI_MARGIN,
            suggest_y + 12,
            WIDTH - HORI_MARGIN * 2,
            SUGGEST_LABEL_HEIGHT,
            {"Label": "Suggestions...", "NoLabel": True,
             "FontHeight": _UI["font_small"],
             "TextColor": _UI["text_secondary"],
             "FontSlant": 2,
            }
        )
        suggest_y += SUGGEST_LABEL_HEIGHT + VERT_SEP + 5

        # Visible list (not dropdown) â€” shows all suggestions at once
        REGEN_BTN_WIDTH = 180
        suggestions_list = add(
            "list_suggestions",
            "ListBox",
            HORI_MARGIN,
            suggest_y,
            WIDTH - HORI_MARGIN * 2 - REGEN_BTN_WIDTH - HORI_SEP,
            SUGGEST_LIST_HEIGHT,
            {"Dropdown": False,
             "BackgroundColor": _UI["bg_section"],
             "FontHeight": _UI["font_small"],
             "TextColor": _UI["text_light"],
             "Border": 1,
             "BorderColor": _UI["border"],
            }
        )

        # Regen button aligned to the right of the list, with mascot
        regen_props = {
            "Label": "  Nouvelles suggestions",
            "FontHeight": _UI["font_small"],
            "FontWeight": 150,
            "TextColor": _UI["text_secondary"],
            "BackgroundColor": _UI["bg_section"],
        }
        if _mascot_url:
            regen_props["ImageURL"] = _mascot_url
            regen_props["ImagePosition"] = 0
            regen_props["ImageAlign"] = 0
        btn_regen_suggestions = add(
            "btn_regen_suggestions",
            "Button",
            WIDTH - HORI_MARGIN - REGEN_BTN_WIDTH,
            suggest_y,
            REGEN_BTN_WIDTH,
            BUTTON_HEIGHT,
            regen_props,
        )
        _add_rollover(btn_regen_suggestions, _UI["bg_section"], _UI["bg_accent"],
                       _mascot_url, _mascot_hover_url)

        # Rollover on the list: highlight selected item color
        if suggestions_list:
            class SuggestionsMouseListener(unohelper.Base, XMouseListener):
                def mousePressed(self, event):
                    return
                def mouseReleased(self, event):
                    return
                def mouseEntered(self, event):
                    try:
                        suggestions_list.getModel().BackgroundColor = _UI["bg_accent"]
                    except Exception:
                        pass
                def mouseExited(self, event):
                    try:
                        suggestions_list.getModel().BackgroundColor = _UI["bg_section"]
                    except Exception:
                        pass
                def disposing(self, event):
                    return
            try:
                suggestions_list.addMouseListener(SuggestionsMouseListener())
            except Exception:
                pass

        link_control = add(
            "link_prompt_file",
            "Button",
            WIDTH - HORI_MARGIN - PROMPT_BTN_WIDTH,
            VERT_MARGIN + 4,
            PROMPT_BTN_WIDTH,
            LABEL_HEIGHT,
            {"Label": "Ouvrir prompt.txt",
             "FontHeight": _UI["font_small"],
             "Tabstop": True,
             "TextColor": _UI["text_secondary"],
            }
        )
        if link_control is None:
            log_to_file("Open prompt button not created")

        frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dialog.createPeer(create("com.sun.star.awt.Toolkit"), window)
        if window:
            ps = window.getPosSize()
            saved_x = self.get_config("edit_dialog_x", None)
            saved_y = self.get_config("edit_dialog_y", None)
            if isinstance(saved_x, (int, float)) and isinstance(saved_y, (int, float)):
                _x = int(saved_x)
                _y = int(saved_y)
            else:
                _x = ps.Width / 2 - WIDTH / 2
                _y = ps.Height / 2 - HEIGHT / 2
            dialog.setPosSize(_x, _y, 0, 0, POS)

        def _extract_snippet(text_value, limit=180):
            value = " ".join((text_value or "").split())
            return value[:limit].rstrip()

        def _generate_prompt_suggestions(text_value):
            """Generate contextual suggestions via the LLM, fallback to static list."""
            snippet = _extract_snippet(text_value, limit=1500)
            if not snippet or len(snippet.strip()) < 10:
                return list(self._FALLBACK_PROMPTS)
            try:
                system = (
                    "LANGUE OBLIGATOIRE : franÃ§ais. Tu ne dois JAMAIS rÃ©pondre en anglais "
                    "ni dans aucune autre langue que le franÃ§ais.\n"
                    "Tu es un assistant qui propose des instructions dâ€™Ã©dition de texte. "
                    "RÃ©ponds UNIQUEMENT avec une liste numÃ©rotÃ©e de 8 instructions courtes "
                    "en franÃ§ais (une par ligne, format: â€˜1. instructionâ€™). "
                    "Chaque instruction doit Ãªtre une consigne dâ€™Ã©dition concrÃ¨te et directe "
                    "(verbe Ã  lâ€™impÃ©ratif en franÃ§ais). "
                    "Adapte les suggestions au contenu, au style et au domaine du texte. "
                    "Ne rÃ©pÃ¨te pas le texte. Pas de commentaire. Pas dâ€™explication."
                )
                prompt = (
                    f"Voici un extrait de texte sÃ©lectionnÃ© par lâ€™utilisateur :\n\n"
                    f"Â«{snippet}Â»\n\n"
                    f"Propose 8 instructions dâ€™Ã©dition pertinentes pour ce texte.\n\n"
                    f"Exemple de format attendu :\n"
                    f"1. Corrige les fautes dâ€™orthographe et de grammaire.\n"
                    f"2. Reformule en style plus concis.\n"
                    f"3. Simplifie le vocabulaire technique.\n\n"
                    f"Tes 8 instructions en franÃ§ais :"
                )
                api_type = str(self.get_config("api_type", "completions")).lower()
                # Use non-streaming HTTP call â€” this runs in a background thread
                # and stream_request must NOT be called from background threads
                # (processEventsToIdle crashes LibreOffice).
                request = self.make_api_request(prompt, system, max_tokens=600, api_type=api_type)
                # Override stream=false for a synchronous call
                import copy as _copy
                req_data = json.loads(request.data.decode("utf-8"))
                req_data["stream"] = False
                request.data = json.dumps(req_data).encode("utf-8")
                try:
                    ssl_ctx = self.get_ssl_context()
                    timeout = int(self.get_config("llm_request_timeout_seconds", 45))
                    with self._urlopen(request, context=ssl_ctx, timeout=timeout) as resp:
                        body = resp.read().decode("utf-8")
                    result = json.loads(body)
                    choices = result.get("choices", [])
                    raw = ""
                    if choices:
                        raw = choices[0].get("message", {}).get("content", "")
                except Exception as e:
                    log_to_file(f"AI suggestions HTTP error: {e}")
                    raw = ""
                raw = raw.strip()
                if not raw:
                    return list(self._FALLBACK_PROMPTS)
                # Strip chain-of-thought blocks (<think>â€¦</think>)
                raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE).lstrip("\n")
                # Parse numbered lines only: "1. ...", "2. ...", etc.
                # This filters out reasoning/thinking text the model may produce.
                lines = []
                for line in raw.split("\n"):
                    line = line.strip()
                    if not line:
                        continue
                    if not re.match(r"^\d+[\.\)\-]\s", line):
                        continue
                    # Remove leading number + dot/parenthesis
                    cleaned = re.sub(r"^\d+[\.\)\-]\s*", "", line).strip()
                    if cleaned and len(cleaned) > 5:
                        lines.append(cleaned)
                if len(lines) >= 3:
                    log_to_file(f"AI suggestions generated: {len(lines)} items")
                    return lines[:10]
                log_to_file(f"AI suggestions too few ({len(lines)}), using fallback")
                return list(self._FALLBACK_PROMPTS)
            except Exception as e:
                log_to_file(f"AI suggestion generation failed: {str(e)}")
                return list(self._FALLBACK_PROMPTS)

        # Loading animation state
        _loading_anim = {"active": False, "thread": None}

        def _start_loading_animation():
            """Animate the suggestions label while LLM generates."""
            _loading_anim["active"] = True
            frames = [
                "Mirai prÃ©pare des suggestions",
                "Mirai prÃ©pare des suggestions .",
                "Mirai prÃ©pare des suggestions . .",
                "Mirai prÃ©pare des suggestions . . .",
            ]
            def _animate():
                idx = 0
                while _loading_anim["active"]:
                    try:
                        if label_suggestions_control:
                            label_suggestions_control.getModel().Label = frames[idx % len(frames)]
                    except Exception:
                        break
                    idx += 1
                    import time
                    time.sleep(0.5)
                # Restore default label when done
                try:
                    if label_suggestions_control:
                        label_suggestions_control.getModel().Label = "Suggestions"
                except Exception:
                    pass
            t = threading.Thread(target=_animate, daemon=True)
            _loading_anim["thread"] = t
            t.start()

        def _stop_loading_animation():
            """Stop the loading animation."""
            _loading_anim["active"] = False

        def _load_suggestions(use_ai=False):
            """Load suggestions into the list. use_ai=True triggers LLM generation."""
            if suggestions_list:
                try:
                    suggestions_list.removeItems(0, suggestions_list.getItemCount())
                except Exception:
                    pass
            if use_ai:
                # Show loading animation
                _start_loading_animation()
                if suggestions_list:
                    try:
                        suggestions_list.addItems(("GÃ©nÃ©ration en cours...",), 0)
                    except Exception:
                        pass
                text_value = ""
                try:
                    _refresh_selection_range()
                    text_value = current_selection["range"].getString()
                except Exception:
                    pass
                # If no selection, grab document body (capped for LLM context)
                if not text_value or len(text_value.strip()) < 10:
                    try:
                        desktop = self.ctx.ServiceManager.createInstanceWithContext(
                            "com.sun.star.frame.Desktop", self.ctx)
                        doc = desktop.getCurrentComponent()
                        if doc and hasattr(doc, "Text"):
                            full_text = doc.Text.getString()
                            # Cap at ~2000 chars to stay within LLM context
                            if len(full_text) > 2000:
                                text_value = full_text[:1000] + "\n[...]\n" + full_text[-800:]
                            else:
                                text_value = full_text
                            log_to_file(f"Suggestions: no selection, using document body ({len(full_text)} chars)")
                    except Exception as e:
                        log_to_file(f"Suggestions: failed to read document body: {str(e)}")
                suggestions = _generate_prompt_suggestions(text_value)
                _stop_loading_animation()
            else:
                suggestions = list(self._FALLBACK_PROMPTS)
            if suggestions_list:
                try:
                    suggestions_list.removeItems(0, suggestions_list.getItemCount())
                except Exception:
                    pass
                if suggestions:
                    try:
                        suggestions_list.addItems(tuple(suggestions), 0)
                    except Exception:
                        pass

        # Show static suggestions immediately, then generate AI suggestions in background
        _load_suggestions(use_ai=False)
        def _bg_load_ai_suggestions():
            try:
                _load_suggestions(use_ai=True)
            except Exception:
                _stop_loading_animation()
        threading.Thread(target=_bg_load_ai_suggestions, daemon=True).start()

        def _refresh_selection_label():
            if label_selection_control:
                try:
                    label_selection_control.getModel().Label = _selection_info()
                    if _has_multiple_styles():
                        label_selection_control.getModel().TextColor = _UI["warning"]
                    else:
                        label_selection_control.getModel().TextColor = _UI["text_light"]
                except Exception:
                    pass

        class SuggestionsItemListener(unohelper.Base, XItemListener):
            def __init__(self, outer):
                self.outer = outer
            def itemStateChanged(self, event):
                try:
                    suggestion = suggestions_list.getSelectedItem() if suggestions_list else ""
                    if suggestion:
                        edit_control.getModel().Text = suggestion
                except Exception:
                    pass
            def disposing(self, event):
                return

        class EditDialogListener(unohelper.Base, XActionListener):
            def actionPerformed(self, event):
                source = getattr(event, "Source", None)
                if source == btn_send:
                    _refresh_selection_range()
                    try:
                        user_input = edit_control.getModel().Text.strip()
                    except Exception:
                        user_input = ""
                    if not user_input:
                        return
                    try:
                        self.outer._run_edit_selection(text, current_selection["range"], user_input)
                    except Exception as e:
                        log_to_file(f"EditSelection dialog failed: {str(e)}")
                elif source == btn_regen_suggestions:
                    _refresh_selection_label()
                    _load_suggestions(use_ai=True)

            def __init__(self, outer):
                self.outer = outer

            def disposing(self, event):
                return

        listener = EditDialogListener(self)
        if btn_send:
            try:
                btn_send.addActionListener(listener)
            except Exception:
                pass
        if btn_regen_suggestions:
            try:
                btn_regen_suggestions.addActionListener(listener)
            except Exception:
                pass
        if suggestions_list:
            try:
                self._suggestions_item_listener = SuggestionsItemListener(self)
                suggestions_list.addItemListener(self._suggestions_item_listener)
            except Exception:
                pass

        class EditDialogWindowListener(unohelper.Base, XWindowListener):
            def __init__(self, outer):
                self.outer = outer
            def _save_pos(self):
                try:
                    ps = dialog.getPosSize()
                    self.outer.set_config("edit_dialog_x", int(ps.X))
                    self.outer.set_config("edit_dialog_y", int(ps.Y))
                except Exception:
                    pass
            def windowClosing(self, event):
                try:
                    self._save_pos()
                    dialog.setVisible(False)
                    dialog.dispose()
                except Exception:
                    pass
                self.outer._edit_dialog = None
            def windowOpened(self, event):
                return
            def windowClosed(self, event):
                return
            def windowMinimized(self, event):
                return
            def windowNormalized(self, event):
                return
            def windowActivated(self, event):
                _refresh_selection_label()
            def windowDeactivated(self, event):
                return
            def disposing(self, event):
                return

        class EditDialogTopWindowListener(unohelper.Base, XTopWindowListener):
            def __init__(self, outer):
                self.outer = outer
            def _save_pos(self):
                try:
                    ps = dialog.getPosSize()
                    self.outer.set_config("edit_dialog_x", int(ps.X))
                    self.outer.set_config("edit_dialog_y", int(ps.Y))
                except Exception:
                    pass
            def windowClosing(self, event):
                try:
                    self._save_pos()
                    dialog.setVisible(False)
                    dialog.dispose()
                except Exception:
                    pass
                self.outer._edit_dialog = None
            def windowOpened(self, event):
                return
            def windowClosed(self, event):
                return
            def windowMinimized(self, event):
                return
            def windowNormalized(self, event):
                return
            def windowActivated(self, event):
                _refresh_selection_label()
            def windowDeactivated(self, event):
                return
            def disposing(self, event):
                return

        try:
            dialog.addWindowListener(EditDialogWindowListener(self))
        except Exception:
            pass
        try:
            peer = dialog.getPeer()
            if peer:
                peer.addTopWindowListener(EditDialogTopWindowListener(self))
        except Exception:
            pass

        class PromptLinkActionListener(unohelper.Base, XActionListener):
            def __init__(self, outer):
                self.outer = outer
            def actionPerformed(self, event):
                try:
                    path_settings = self.outer.sm.createInstanceWithContext(
                        "com.sun.star.util.PathSettings", self.outer.ctx
                    )
                    user_config_path = getattr(path_settings, "UserConfig")
                    if user_config_path.startswith("file://") or user_config_path.startswith("file:"):
                        user_config_path = str(uno.fileUrlToSystemPath(user_config_path))
                    prompt_log_path = os.path.join(user_config_path, "prompt.txt")
                    if not os.path.exists(prompt_log_path):
                        with open(prompt_log_path, "a", encoding="utf-8") as f:
                            f.write("")
                    prompt_url = uno.systemPathToFileUrl(prompt_log_path)
                    shell = self.outer.ctx.getServiceManager().createInstanceWithContext(
                        "com.sun.star.system.SystemShellExecute", self.outer.ctx
                    )
                    shell.execute(prompt_url, "", 0)
                except Exception as e:
                    log_to_file(f"Failed to open prompt.txt: {str(e)}")
            def disposing(self, event):
                return

        if link_control:
            try:
                self._prompt_link_action_listener = PromptLinkActionListener(self)
                link_control.addActionListener(self._prompt_link_action_listener)
            except Exception:
                pass

        dialog.setVisible(True)
        self._edit_dialog = dialog

        def _selection_refresh_loop():
            while True:
                try:
                    if self._edit_dialog is None or not dialog.isVisible():
                        break
                except Exception:
                    break
                _refresh_selection_label()
                time.sleep(3)

        try:
            threading.Thread(target=_selection_refresh_loop, daemon=True).start()
        except Exception:
            pass

    # â”€â”€ Calc-specific static suggestions (transform instructions) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    _FALLBACK_CALC_TRANSFORM_PROMPTS = [
        "Traduire en anglais",
        "Mettre la premiÃ¨re lettre en majuscule",
        "RÃ©sumer en une phrase courte",
        "Extraire les mots-clÃ©s (sÃ©parÃ©s par des virgules)",
        "Classifier comme Positif / NÃ©gatif / Neutre",
        "Corriger l'orthographe et la grammaire",
        "Normaliser le format (ex: prÃ©nom nom â†’ PRÃ‰NOM NOM)",
        "Extraire le premier nombre trouvÃ©",
        "DÃ©tecter la langue (ex: FR / EN / DE)",
        "Reformuler de faÃ§on plus formelle",
    ]

    def _show_calc_input_dialog(self, context_label="", title="MIrAI â€” Transformer les cellules", ok_label="Transformer", cell_content="") -> str:
        """DSFR-styled modal input dialog for Calc actions.

        Mirrors the visual structure of _show_edit_selection_dialog:
        section header in primary blue, selection-info label, text area,
        suggestions list with click-to-fill, Send + Close buttons.

        Returns the instruction string entered by the user, or "" on cancel.
        """
        WIDTH = 740
        HORI_MARGIN = 14
        VERT_MARGIN = 12
        BUTTON_WIDTH = 140
        BUTTON_HEIGHT = 30
        HORI_SEP = 10
        VERT_SEP = 8
        LABEL_HEIGHT = 22
        EDIT_HEIGHT = 120
        SUGGEST_LABEL_HEIGHT = 18
        SUGGEST_LIST_HEIGHT = 120
        REGEN_BTN_WIDTH = 180
        HEIGHT = (
            VERT_MARGIN * 2
            + LABEL_HEIGHT + VERT_SEP
            + EDIT_HEIGHT + VERT_SEP
            + BUTTON_HEIGHT + VERT_SEP
            + SUGGEST_LABEL_HEIGHT + VERT_SEP
            + SUGGEST_LIST_HEIGHT + VERT_MARGIN
        )

        from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
        ctx = uno.getComponentContext()
        def create(name):
            return ctx.getServiceManager().createInstanceWithContext(name, ctx)

        dialog = create("com.sun.star.awt.UnoControlDialog")
        dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
        dialog.setModel(dialog_model)
        dialog.setVisible(False)
        dialog.setTitle(title)
        dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)
        try:
            dialog_model.BackgroundColor = _UI["bg"]
        except Exception:
            pass
        try:
            dialog_model.AlwaysOnTop = True
        except Exception:
            pass
        try:
            dialog_model.Sizeable = True
        except Exception:
            pass
        try:
            dialog_model.Closeable = True
        except Exception:
            pass

        def add(name, ctrl_type, x_, y_, width_, height_, props):
            try:
                m = dialog_model.createInstance("com.sun.star.awt.UnoControl" + ctrl_type + "Model")
            except Exception as e:
                log_to_file(f"_show_calc_input_dialog: unsupported control {name}/{ctrl_type}: {e}")
                return None
            try:
                dialog_model.insertByName(name, m)
            except Exception as e:
                log_to_file(f"_show_calc_input_dialog: insert failed {name}: {e}")
                return None
            ctrl = dialog.getControl(name)
            try:
                ctrl.setPosSize(x_, y_, width_, height_, POSSIZE)
            except Exception:
                pass
            for k, v in props.items():
                try:
                    setattr(m, k, v)
                except Exception:
                    pass
            return ctrl

        OFFSET_BELOW = 20
        label_max_width = WIDTH - HORI_MARGIN * 2

        # Section header
        add("label_title", "FixedText", HORI_MARGIN, VERT_MARGIN, label_max_width, LABEL_HEIGHT, {
            "Label": ok_label + " les cellules", "NoLabel": True,
            "FontHeight": _UI["font_section"],
            "TextColor": _UI["primary"],
            "FontWeight": 150,
        })

        # Selection-info label (cell range + count)
        add("label_context", "FixedText",
            HORI_MARGIN, VERT_MARGIN + LABEL_HEIGHT - 6 + OFFSET_BELOW,
            label_max_width, SUGGEST_LABEL_HEIGHT, {
            "Label": context_label, "NoLabel": True,
            "FontHeight": _UI["font_small"],
            "TextColor": _UI["text_light"],
        })

        # Instruction edit area
        edit_y = VERT_MARGIN + LABEL_HEIGHT + VERT_SEP + OFFSET_BELOW
        edit_control = add("edit_instruction", "Edit",
            HORI_MARGIN, edit_y, WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {
            "Text": "", "MultiLine": True,
            "BackgroundColor": _UI["bg_section"],
            "FontHeight": _UI["font_label"],
        })

        # Send button with mascot icon
        send_y = edit_y + EDIT_HEIGHT + VERT_SEP
        _mascot_path = os.path.join(_MIRAI_DIR, "icons", "mascot16.png")
        _mascot_hover_path = os.path.join(_MIRAI_DIR, "icons", "mascot16_hover.png")
        _mascot_url = ""
        _mascot_hover_url = ""
        try:
            if os.path.exists(_mascot_path):
                _mascot_url = uno.systemPathToFileUrl(_mascot_path)
            if os.path.exists(_mascot_hover_path):
                _mascot_hover_url = uno.systemPathToFileUrl(_mascot_hover_path)
        except Exception:
            pass

        send_btn_props = {
            "Label": f"  {ok_label}",
            "FontHeight": _UI["font_label"],
            "FontWeight": 150,
            "TextColor": _UI["btn_primary_fg"],
            "BackgroundColor": _UI["btn_primary_bg"],
        }
        if _mascot_url:
            send_btn_props["ImageURL"] = _mascot_url
            send_btn_props["ImagePosition"] = 0
            send_btn_props["ImageAlign"] = 0
        btn_send = add("btn_send", "Button",
            WIDTH - HORI_MARGIN - BUTTON_WIDTH, send_y,
            BUTTON_WIDTH, BUTTON_HEIGHT + 4, send_btn_props)

        def _add_rollover(ctrl, normal_bg, hover_bg, icon_url="", icon_hover_url=""):
            if not ctrl:
                return
            class _RL(unohelper.Base, XMouseListener):
                def mousePressed(self, e): return
                def mouseReleased(self, e): return
                def mouseEntered(self, e):
                    try:
                        m = ctrl.getModel()
                        m.BackgroundColor = hover_bg
                        m.FontWeight = 200
                        if icon_hover_url:
                            m.ImageURL = icon_hover_url
                    except Exception:
                        pass
                def mouseExited(self, e):
                    try:
                        m = ctrl.getModel()
                        m.BackgroundColor = normal_bg
                        m.FontWeight = 150
                        if icon_url:
                            m.ImageURL = icon_url
                    except Exception:
                        pass
                def disposing(self, e): return
            try:
                ctrl.addMouseListener(_RL())
            except Exception:
                pass

        _add_rollover(btn_send, _UI["btn_primary_bg"], _UI["primary_hover"],
                      _mascot_url, _mascot_hover_url)

        # Separator + suggestions
        suggest_y = send_y + BUTTON_HEIGHT + VERT_SEP + 4
        add("line_sep", "FixedLine",
            HORI_MARGIN, suggest_y - VERT_SEP // 2, WIDTH - HORI_MARGIN * 2, 6, {})
        add("label_suggestions", "FixedText",
            HORI_MARGIN, suggest_y + 12, WIDTH - HORI_MARGIN * 2, SUGGEST_LABEL_HEIGHT, {
            "Label": "Suggestions...", "NoLabel": True,
            "FontHeight": _UI["font_small"],
            "TextColor": _UI["text_secondary"],
            "FontSlant": 2,
        })
        suggest_y += SUGGEST_LABEL_HEIGHT + VERT_SEP + 5

        suggestions_list = add("list_suggestions", "ListBox",
            HORI_MARGIN, suggest_y,
            WIDTH - HORI_MARGIN * 2 - REGEN_BTN_WIDTH - HORI_SEP, SUGGEST_LIST_HEIGHT, {
            "Dropdown": False,
            "BackgroundColor": _UI["bg_section"],
            "FontHeight": _UI["font_small"],
            "TextColor": _UI["text_light"],
            "Border": 1,
            "BorderColor": _UI["border"],
        })
        def _generate_calc_suggestions(content):
            """Generate contextual Calc transform suggestions via LLM, fallback to static list."""
            if not content or len(content.strip()) < 3:
                return list(self._FALLBACK_CALC_TRANSFORM_PROMPTS)
            try:
                system = (
                    "Tu es un assistant de transformation de donnÃ©es pour un tableur. "
                    "RÃ©ponds UNIQUEMENT avec une liste numÃ©rotÃ©e de 8 transformations courtes "
                    "(une par ligne, format: '1. transformation'). "
                    "Chaque transformation doit Ãªtre une consigne concrÃ¨te commenÃ§ant par un verbe "
                    "Ã  l'impÃ©ratif, adaptÃ©e au type et au contenu des cellules fournies. "
                    "Pas de commentaire, pas d'explication."
                )
                prompt = (
                    "Voici des exemples de valeurs des cellules sÃ©lectionnÃ©es :\n\n"
                    f"Â«{content[:500]}Â»\n\n"
                    "Propose 8 transformations pertinentes pour ces donnÃ©es."
                )
                api_type = str(self.get_config("api_type", "completions")).lower()
                request = self.make_api_request(prompt, system, max_tokens=400, api_type=api_type)
                accumulated = []
                def _collect(chunk):
                    accumulated.append(chunk)
                self.stream_request(request, api_type, _collect)
                raw = "".join(accumulated).strip()
                if not raw:
                    return list(self._FALLBACK_CALC_TRANSFORM_PROMPTS)
                lines = []
                for line in raw.split("\n"):
                    line = line.strip()
                    if not line:
                        continue
                    cleaned = re.sub(r"^\d+[\.\)\-]\s*", "", line).strip()
                    if cleaned and len(cleaned) > 5:
                        lines.append(cleaned)
                if len(lines) >= 3:
                    return lines[:10]
                return list(self._FALLBACK_CALC_TRANSFORM_PROMPTS)
            except Exception:
                return list(self._FALLBACK_CALC_TRANSFORM_PROMPTS)

        def _set_suggestions_ui(suggestions):
            if not suggestions_list:
                return
            try:
                suggestions_list.removeItems(0, suggestions_list.getItemCount())
            except Exception:
                pass
            if suggestions:
                try:
                    suggestions_list.addItems(tuple(suggestions), 0)
                except Exception:
                    pass

        def _load_cached_suggestions():
            try:
                cached = self._get_config_from_file("calc_transform_suggestions_cache", None)
                if isinstance(cached, list) and len(cached) >= 3:
                    return cached
            except Exception:
                pass
            return None

        cached = _load_cached_suggestions()
        _set_suggestions_ui(cached if cached else list(self._FALLBACK_CALC_TRANSFORM_PROMPTS))

        def _bg_ai_suggestions():
            try:
                suggestions = _generate_calc_suggestions(cell_content)
                if suggestions and suggestions != list(self._FALLBACK_CALC_TRANSFORM_PROMPTS):
                    try:
                        self.set_config("calc_transform_suggestions_cache", suggestions)
                    except Exception:
                        pass
                _set_suggestions_ui(suggestions)
            except Exception:
                pass
        threading.Thread(target=_bg_ai_suggestions, daemon=True).start()

        regen_props = {
            "Label": "  Nouvelles suggestions",
            "FontHeight": _UI["font_small"],
            "FontWeight": 150,
            "TextColor": _UI["text_secondary"],
            "BackgroundColor": _UI["bg_section"],
        }
        if _mascot_url:
            regen_props["ImageURL"] = _mascot_url
            regen_props["ImagePosition"] = 0
            regen_props["ImageAlign"] = 0
        btn_regen = add("btn_regen", "Button",
            WIDTH - HORI_MARGIN - REGEN_BTN_WIDTH, suggest_y,
            REGEN_BTN_WIDTH, BUTTON_HEIGHT, regen_props)
        _add_rollover(btn_regen, _UI["bg_section"], _UI["bg_accent"],
                      _mascot_url, _mascot_hover_url)

        # Position dialog
        frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dialog.createPeer(create("com.sun.star.awt.Toolkit"), window)
        saved_x = self.get_config("calc_input_dialog_x", None)
        saved_y = self.get_config("calc_input_dialog_y", None)
        if window:
            ps = window.getPosSize()
            if isinstance(saved_x, (int, float)) and isinstance(saved_y, (int, float)):
                _x, _y = int(saved_x), int(saved_y)
            else:
                _x = ps.Width / 2 - WIDTH / 2
                _y = ps.Height / 2 - HEIGHT / 2
            dialog.setPosSize(_x, _y, 0, 0, POS)

        # State
        result = {"text": ""}

        def _save_pos():
            try:
                ps = dialog.getPosSize()
                self.set_config("calc_input_dialog_x", int(ps.X))
                self.set_config("calc_input_dialog_y", int(ps.Y))
            except Exception:
                pass

        # Listeners
        class SendListener(unohelper.Base, XActionListener):
            def actionPerformed(self, event):
                try:
                    result["text"] = edit_control.getModel().Text.strip()
                except Exception:
                    pass
                _save_pos()
                try:
                    dialog.endExecute()
                except Exception:
                    pass
            def disposing(self, event):
                return

        class RegenListener(unohelper.Base, XActionListener):
            def actionPerformed(self, event):
                try:
                    threading.Thread(
                        target=_bg_ai_suggestions,
                        daemon=True,
                    ).start()
                except Exception:
                    pass
            def disposing(self, event):
                return

        class SuggestItemListener(unohelper.Base, XItemListener):
            def itemStateChanged(self, event):
                try:
                    selected = suggestions_list.getSelectedItem() if suggestions_list else ""
                    if selected and edit_control:
                        edit_control.getModel().Text = selected
                except Exception:
                    pass
            def disposing(self, event):
                return

        if btn_send:
            try:
                btn_send.addActionListener(SendListener())
            except Exception:
                pass
        if btn_regen:
            try:
                btn_regen.addActionListener(RegenListener())
            except Exception:
                pass
        if suggestions_list:
            try:
                suggestions_list.addItemListener(SuggestItemListener())
            except Exception:
                pass

        if edit_control:
            try:
                edit_control.setFocus()
            except Exception:
                pass

        dialog.execute()
        try:
            dialog.dispose()
        except Exception:
            pass
        return result["text"]

    # â”€â”€ Calc formula prompts persistence â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    def _prompts_calc_path(self):
        """Path to the Calc prompts history file."""
        try:
            return os.path.join(os.path.dirname(self._profile_config_path), "prompts_calc.txt")
        except Exception:
            return os.path.join(os.path.expanduser("~"), "prompts_calc.txt")

    def _load_prompts_calc(self):
        """Load saved prompts (most-recent-first, max 100)."""
        try:
            with open(self._prompts_calc_path(), "r", encoding="utf-8") as f:
                lines = [l.rstrip("\n") for l in f if l.strip()]
            return lines[:100]
        except Exception:
            return []

    def _save_prompt_calc(self, prompt: str):
        """Prepend prompt to the history file (deduplicated, max 100 lines)."""
        try:
            existing = self._load_prompts_calc()
            deduped = [p for p in existing if p != prompt]
            lines = [prompt] + deduped
            with open(self._prompts_calc_path(), "w", encoding="utf-8") as f:
                f.write("\n".join(lines[:100]) + "\n")
        except Exception:
            pass

    def _show_formula_assistant_dialog(
        self,
        schema_context: str = "",
        history_lines: list = None,
        on_generate=None,
        on_apply=None,
        schema_builder=None,
        title: str = "MIrAI â€” Assistant Formule",
    ) -> None:
        """Non-modal multi-turn formula assistant dialog with preview.

        Layout (topâ†’bottom):
          Input zone (label + textarea + GÃ©nÃ©rer button)
          Context strip
          History zone (label + small utils + clickable listbox)

        on_generate(user_input) â€” called on GÃ©nÃ©rer, returns new history lines.
          Does NOT apply the formula â€” only previews it.
        on_apply() â€” called on Appliquer, applies the previewed formula.
        schema_builder(raw_selection) â€” called on selection change, returns
          (on_generate_fn, schema_ctx_str, on_apply_fn). When provided, a
          XSelectionChangeListener keeps the context strip live.
        Closing the window (X) disposes the dialog.
        """
        if history_lines is None:
            history_lines = []

        WIDTH = 700
        HORI_MARGIN = 14
        VERT_MARGIN = 12
        VERT_SEP = 8
        LABEL_HEIGHT = 20
        CONTEXT_HEIGHT = 36       # 2 lines of schema info
        HISTORY_HEIGHT = 140      # clickable conversation history (listbox)
        DETAIL_HEIGHT = 80        # formula explanation + alternative
        INPUT_HEIGHT = 70         # user input area
        BUTTON_HEIGHT = 30
        BUTTON_WIDTH = 130

        HEIGHT = (
            VERT_MARGIN
            + LABEL_HEIGHT + VERT_SEP          # section header
            + LABEL_HEIGHT + VERT_SEP          # "Votre demande" label
            + INPUT_HEIGHT + VERT_SEP          # input textarea
            + BUTTON_HEIGHT + VERT_SEP         # GÃ©nÃ©rer + Appliquer button row
            + DETAIL_HEIGHT + VERT_SEP         # formula detail (explanation + alt)
            + CONTEXT_HEIGHT + VERT_SEP        # schema context strip
            + LABEL_HEIGHT + VERT_SEP          # "Conversation" label row (with utils)
            + HISTORY_HEIGHT + VERT_MARGIN     # clickable conversation history
        )

        # PosSize constants: X=1 Y=2 WIDTH=4 HEIGHT=8 SIZE=12 POSSIZE=15
        _POSSIZE = 15
        _SIZE = 12
        from com.sun.star.awt import XActionListener, XItemListener

        self._log("[formula_dlg] creating dialog")
        ctx = uno.getComponentContext()
        sm = ctx.getServiceManager()

        def _cr(n):
            return sm.createInstanceWithContext(n, ctx)

        dlg = _cr("com.sun.star.awt.UnoControlDialog")
        dlg_m = _cr("com.sun.star.awt.UnoControlDialogModel")
        dlg.setModel(dlg_m)
        dlg.setVisible(False)
        dlg.setTitle(title)
        dlg.setPosSize(0, 0, WIDTH, HEIGHT, _SIZE)

        try:
            dlg_m.BackgroundColor = _UI["bg"]
        except Exception:
            pass

        def _add(name, ctrl_type, x, y, w, h, props):
            m = dlg_m.createInstance("com.sun.star.awt.UnoControl" + ctrl_type + "Model")
            dlg_m.insertByName(name, m)
            c = dlg.getControl(name)
            c.setPosSize(x, y, w, h, _POSSIZE)
            for k, v in props.items():
                try:
                    setattr(m, k, v)
                except Exception:
                    pass
            return c

        try:
            from com.sun.star.awt.FontWeight import BOLD
        except Exception:
            BOLD = 150

        y = VERT_MARGIN

        # â”€â”€ Section header â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        _add("lbl_header", "FixedText", HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": "ðŸ¤– MIrAI â€” Assistant Formule",
            "FontHeight": _UI["font_section"],
            "FontWeight": BOLD,
            "TextColor": _UI["text_on_dark"],
            "BackgroundColor": _UI["bg_header"],
        })
        y += LABEL_HEIGHT + VERT_SEP

        # â”€â”€ Input label â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        _add("lbl_input", "FixedText", HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": "Votre demande :",
            "FontHeight": _UI["font_label"],
            "FontWeight": BOLD,
            "TextColor": _UI["text"],
        })
        y += LABEL_HEIGHT + VERT_SEP

        # â”€â”€ Input text area â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        _add("txt_input", "Edit", HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, INPUT_HEIGHT, {
            "Text": "",
            "MultiLine": True,
            "VScroll": False,
            "FontHeight": _UI["font_body"],
            "BackgroundColor": _UI["bg_input"],
            "Border": 1,
        })
        y += INPUT_HEIGHT + VERT_SEP

        # â”€â”€ GÃ©nÃ©rer + Appliquer buttons (right-aligned) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        APPLY_WIDTH = 110
        btn_x_apply = WIDTH - HORI_MARGIN - APPLY_WIDTH
        btn_x_send = btn_x_apply - BUTTON_WIDTH - 8

        _add("btn_send", "Button", btn_x_send, y, BUTTON_WIDTH, BUTTON_HEIGHT, {
            "Label": "âš¡ PrÃ©visualiser",
            "PushButtonType": 0,
            "DefaultButton": True,
            "FontHeight": _UI["font_label"],
            "BackgroundColor": _UI["btn_primary_bg"],
            "TextColor": _UI["btn_primary_fg"],
        })
        _add("btn_apply", "Button", btn_x_apply, y, APPLY_WIDTH, BUTTON_HEIGHT, {
            "Label": "âœ“ Appliquer",
            "PushButtonType": 0,
            "FontHeight": _UI["font_label"],
            "BackgroundColor": _UI["success"],
            "TextColor": _UI["text_on_dark"],
        })
        y += BUTTON_HEIGHT + VERT_SEP

        # â”€â”€ Formula detail zone (explanation + alternative) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        _add("txt_detail", "Edit", HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, DETAIL_HEIGHT, {
            "Text": "La formule et son explication apparaÃ®tront ici aprÃ¨s la prÃ©visualisation.",
            "MultiLine": True,
            "ReadOnly": True,
            "VScroll": True,
            "FontHeight": _UI["font_small"],
            "TextColor": _UI["text_secondary"],
            "BackgroundColor": _UI["bg_section"],
            "Border": 1,
            "BorderColor": _UI["border"],
        })
        y += DETAIL_HEIGHT + VERT_SEP

        # â”€â”€ Schema context strip â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        _add("lbl_ctx", "FixedText", HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, CONTEXT_HEIGHT, {
            "Label": schema_context or "Aucun contexte disponible",
            "FontHeight": _UI["font_small"],
            "TextColor": _UI["text_secondary"],
            "BackgroundColor": _UI["bg_section"],
            "MultiLine": True,
        })
        y += CONTEXT_HEIGHT + VERT_SEP

        # â”€â”€ History label row  (label + "Viderâ€¦" + "Ouvrir promptsâ€¦") â”€â”€
        lbl_hist_w = WIDTH - HORI_MARGIN * 2 - 90 - 8 - 120 - 8
        _add("lbl_hist", "FixedText", HORI_MARGIN, y, lbl_hist_w, LABEL_HEIGHT, {
            "Label": "Conversation :",
            "FontHeight": _UI["font_label"],
            "FontWeight": BOLD,
            "TextColor": _UI["text"],
        })
        btn_clear_x = HORI_MARGIN + lbl_hist_w + 8
        _add("btn_clear", "Button", btn_clear_x, y, 90, LABEL_HEIGHT, {
            "Label": "Viderâ€¦",
            "PushButtonType": 0,
            "FontHeight": _UI["font_small"],
        })
        btn_open_x = btn_clear_x + 90 + 8
        _add("btn_open_prompts", "Button", btn_open_x, y, 120, LABEL_HEIGHT, {
            "Label": "Ouvrir promptsâ€¦",
            "PushButtonType": 0,
            "FontHeight": _UI["font_small"],
        })
        y += LABEL_HEIGHT + VERT_SEP

        # â”€â”€ History listbox (clickable â€” â–¶ lines refill input) â”€â”€â”€â”€â”€â”€â”€â”€
        _add("lst_history", "ListBox", HORI_MARGIN, y, WIDTH - HORI_MARGIN * 2, HISTORY_HEIGHT, {
            "StringItemList": tuple(history_lines),
            "FontHeight": _UI["font_body"],
            "BackgroundColor": _UI["bg_section"],
            "Border": 1,
            "MultiSelection": False,
            "Dropdown": False,
        })

        _job = self  # capture outer instance for inner class closures
        # Mutable state â€” on_generate replaced in-place on selection change
        _job._formula_dialog_state = {
            "on_generate": on_generate,
            "on_apply": on_apply,
            "history_lines": history_lines,
            "schema_builder": schema_builder,
            "sel_listener": None,   # (listener, controller) set after createPeer
        }

        class GenerateListener(unohelper.Base, XActionListener):
            def actionPerformed(self, _ev):
                source = getattr(_ev, "Source", None)
                state = _job._formula_dialog_state
                if state is None:
                    return

                def _set_busy(busy, label=""):
                    """Toggle busy state on the dialog."""
                    try:
                        btn = dlg.getControl("btn_send")
                        lbl = dlg.getControl("lbl_input")
                        if busy:
                            btn.getModel().Label = "â³ Mirai rÃ©flÃ©chit..."
                            btn.setEnable(False)
                            lbl.getModel().Label = label or "Mirai gÃ©nÃ¨re la formule..."
                            lbl.getModel().TextColor = _UI["primary"]
                        else:
                            btn.getModel().Label = "âš¡ PrÃ©visualiser"
                            btn.setEnable(True)
                            lbl.getModel().Label = "Votre demande :"
                            lbl.getModel().TextColor = _UI["text"]
                    except Exception:
                        pass

                # â”€â”€ Appliquer button â”€â”€
                try:
                    apply_ctrl = dlg.getControl("btn_apply")
                except Exception:
                    apply_ctrl = None
                if source == apply_ctrl:
                    on_apply_fn = state.get("on_apply")
                    if on_apply_fn is None:
                        return
                    try:
                        _set_busy(True, "Application de la formule...")
                        result_lines = on_apply_fn()
                        state["history_lines"].extend(result_lines or [])
                        dlg.getControl("lst_history").getModel().StringItemList = tuple(state["history_lines"])
                        dlg.getControl("lst_history").selectItemPos(len(state["history_lines"]) - 1, True)
                    except Exception as e:
                        _job._log(f"[formula_dlg] apply error: {e}")
                    finally:
                        _set_busy(False)
                    return

                # â”€â”€ PrÃ©visualiser button â”€â”€
                try:
                    user_input = dlg.getControl("txt_input").getText().strip()
                except Exception:
                    return
                if not user_input:
                    return
                if state.get("on_generate") is None:
                    return
                try:
                    _set_busy(True)
                    result = state["on_generate"](user_input)
                    # on_generate returns (lines, detail_text) or just lines
                    if isinstance(result, tuple) and len(result) == 2:
                        new_lines, detail_text = result
                    else:
                        new_lines = result
                        detail_text = ""
                    state["history_lines"].extend(new_lines or [])
                    _job._save_prompt_calc(user_input)
                    dlg.getControl("lst_history").getModel().StringItemList = tuple(state["history_lines"])
                    dlg.getControl("lst_history").selectItemPos(len(state["history_lines"]) - 1, True)
                    dlg.getControl("txt_input").getModel().Text = ""
                    # Update detail zone
                    if detail_text:
                        try:
                            dlg.getControl("txt_detail").getModel().Text = detail_text
                            dlg.getControl("txt_detail").getModel().TextColor = _UI["text"]
                        except Exception:
                            pass
                except Exception as e:
                    _job._log(f"[formula_dlg] generate error: {e}")
                finally:
                    _set_busy(False)

        class ClearListener(unohelper.Base, XActionListener):
            def actionPerformed(self, _ev):
                try:
                    mb = _cr("com.sun.star.awt.Toolkit")
                    frame2 = _cr("com.sun.star.frame.Desktop").getCurrentFrame()
                    win2 = frame2.getContainerWindow() if frame2 else None
                    mbox = mb.createMessageBox(win2, 3, 3, "Confirmer", "Vider l'historique des demandes ?")
                    if mbox.execute() == 2:  # YES = 2
                        import os as _os
                        try:
                            _os.remove(_job._prompts_calc_path())
                        except Exception:
                            pass
                        _job._formula_dialog_state["history_lines"].clear()
                        try:
                            dlg.getControl("lst_history").getModel().StringItemList = ()
                        except Exception:
                            pass
                except Exception:
                    pass

        class OpenPromptsListener(unohelper.Base, XActionListener):
            def actionPerformed(self, _ev):
                import subprocess as _sub
                import os as _os
                try:
                    path = _job._prompts_calc_path()
                    if not _os.path.exists(path):
                        open(path, "w").close()
                    _sub.Popen(["open", path])
                except Exception:
                    pass

        class HistorySelectListener(unohelper.Base, XItemListener):
            def itemStateChanged(self, ev):
                try:
                    idx = ev.Selected
                    if idx >= 0:
                        items = dlg.getControl("lst_history").getModel().StringItemList
                        if idx < len(items) and items[idx].startswith("â–¶ "):
                            dlg.getControl("txt_input").getModel().Text = items[idx][2:]
                except Exception:
                    pass

        class FormulaDialogTopWindowListener(unohelper.Base, XTopWindowListener):
            def windowClosing(self, _ev):
                try:
                    ps = dlg.getPosSize()
                    _job.set_config("formula_dialog_x", int(ps.X))
                    _job.set_config("formula_dialog_y", int(ps.Y))
                except Exception:
                    pass
                try:
                    dlg.setVisible(False)
                    dlg.dispose()
                except Exception:
                    pass
                # Detach selection listener before disposing
                try:
                    lc = _job._formula_dialog_state.get("sel_listener") if _job._formula_dialog_state else None
                    if lc:
                        lc[1].removeSelectionChangeListener(lc[0])
                except Exception:
                    pass
                _job._formula_dialog = None
                _job._formula_dialog_state = None
            def windowOpened(self, _ev): return
            def windowClosed(self, _ev): return
            def windowMinimized(self, _ev): return
            def windowNormalized(self, _ev): return
            def windowActivated(self, _ev): return
            def windowDeactivated(self, _ev): return
            def disposing(self, _ev): return

        try:
            from com.sun.star.view import XSelectionChangeListener as _XSCListener
        except Exception:
            _XSCListener = None

        class FormulaSelectionListener(unohelper.Base, *([_XSCListener] if _XSCListener else [])):
            """Listens to cell selection changes and refreshes the dialog context."""
            def selectionChanged(self, ev):
                state = _job._formula_dialog_state
                if state is None or state.get("schema_builder") is None:
                    return
                try:
                    new_sel = ev.Source.getSelection()
                    build_result = state["schema_builder"](new_sel)
                    new_on_gen = build_result[0]
                    new_sc = build_result[1]
                    new_on_apply = build_result[2] if len(build_result) > 2 else None
                    if new_on_gen is None:
                        return
                    state["on_generate"] = new_on_gen
                    if new_on_apply is not None:
                        state["on_apply"] = new_on_apply
                    # Add separator to history so the user sees the context switch
                    hl = state["history_lines"]
                    if hl:
                        hl.append(f"â”€â”€ {new_sc.splitlines()[0]} â”€â”€")
                    try:
                        dlg.getControl("lbl_ctx").getModel().Label = new_sc
                        dlg.getControl("lst_history").getModel().StringItemList = tuple(hl)
                        if hl:
                            dlg.getControl("lst_history").selectItemPos(len(hl) - 1, True)
                    except Exception:
                        pass
                except Exception as e:
                    _job._log(f"[formula_dlg] selectionChanged error: {e}")
            def disposing(self, _ev): return

        _gen_listener = GenerateListener()
        dlg.getControl("btn_send").addActionListener(_gen_listener)
        dlg.getControl("btn_apply").addActionListener(_gen_listener)
        dlg.getControl("btn_clear").addActionListener(ClearListener())
        dlg.getControl("btn_open_prompts").addActionListener(OpenPromptsListener())
        try:
            dlg.getControl("lst_history").addItemListener(HistorySelectListener())
        except Exception:
            pass

        # Position dialog â€” remember last position
        _saved_x = self.get_config("formula_dialog_x", None)
        _saved_y = self.get_config("formula_dialog_y", None)
        toolkit = _cr("com.sun.star.awt.Toolkit")
        frame = _cr("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dlg.createPeer(toolkit, window)

        try:
            peer = dlg.getPeer()
            if peer:
                peer.addTopWindowListener(FormulaDialogTopWindowListener())
        except Exception:
            pass

        # Register selection change listener on the Calc controller
        try:
            ctrl = frame.getController() if frame else None
            if ctrl and schema_builder is not None:
                sl = FormulaSelectionListener()
                ctrl.addSelectionChangeListener(sl)
                _job._formula_dialog_state["sel_listener"] = (sl, ctrl)
        except Exception as e:
            _job._log(f"[formula_dlg] sel_listener register error: {e}")

        if _saved_x is not None and _saved_y is not None:
            try:
                dlg.setPosSize(int(_saved_x), int(_saved_y), WIDTH, HEIGHT, _POSSIZE)
            except Exception:
                pass
        else:
            if window:
                ps = window.getPosSize()
                cx = ps.X + (ps.Width - WIDTH) // 2
                cy = ps.Y + (ps.Height - HEIGHT) // 4
                dlg.setPosSize(cx, cy, WIDTH, HEIGHT, _POSSIZE)

        # Select last item in history listbox
        try:
            if history_lines:
                dlg.getControl("lst_history").selectItemPos(len(history_lines) - 1, True)
        except Exception:
            pass

        dlg.setVisible(True)
        self._formula_dialog = dlg

    def credentials_box(self, title="Device Management", login_label="Login", password_label="Mot de passe"):
        """Dialog with login + password and a show/hide toggle."""
        WIDTH = 540
        HORI_MARGIN = 16
        VERT_MARGIN = 14
        BUTTON_WIDTH = 110
        BUTTON_HEIGHT = 30
        HORI_SEP = 10
        VERT_SEP = 8
        LABEL_HEIGHT = 20
        EDIT_HEIGHT = 28
        TOGGLE_WIDTH = 90
        HEIGHT = VERT_MARGIN * 2 + (LABEL_HEIGHT + EDIT_HEIGHT + VERT_SEP) * 2 + BUTTON_HEIGHT + VERT_SEP * 2
        import uno
        from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
        from com.sun.star.awt.PushButtonType import OK, CANCEL
        ctx = uno.getComponentContext()
        def create(name):
            return ctx.getServiceManager().createInstanceWithContext(name, ctx)
        dialog = create("com.sun.star.awt.UnoControlDialog")
        dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
        dialog.setModel(dialog_model)
        try:
            dialog_model.BackgroundColor = _UI["bg"]
        except Exception:
            pass
        dialog.setVisible(False)
        dialog.setTitle(title)
        dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)

        def add(name, type, x_, y_, width_, height_, props):
            try:
                model = dialog_model.createInstance("com.sun.star.awt.UnoControl" + type + "Model")
            except Exception as e:
                log_to_file(f"Dialog control type unsupported: name={name} type={type} error={str(e)}")
                return None
            try:
                dialog_model.insertByName(name, model)
            except Exception as e:
                log_to_file(f"Dialog insert failed: name={name} type={type} error={str(e)}")
                return None
            control = dialog.getControl(name)
            try:
                control.setPosSize(x_, y_, width_, height_, POSSIZE)
            except Exception as e:
                log_to_file(f"Dialog size failed: name={name} type={type} error={str(e)}")
            for key, value in props.items():
                try:
                    setattr(model, key, value)
                except Exception as e:
                    log_to_file(f"Dialog prop unsupported: control={name} type={type} prop={key} error={str(e)}")
            return control

        current_y = VERT_MARGIN
        # Section header
        add("section_auth", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": "Authentification", "NoLabel": True,
            "FontHeight": _UI["font_section"],
            "TextColor": _UI["primary"],
            "FontWeight": 150,
        })
        current_y += LABEL_HEIGHT + VERT_SEP

        add("label_login", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": str(login_label), "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text"],
        })
        current_y += LABEL_HEIGHT + VERT_SEP
        add("edit_login", "Edit", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {
            "Text": "", "BackgroundColor": _UI["bg_input"],
        })
        current_y += EDIT_HEIGHT + VERT_SEP

        add("label_password", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": str(password_label), "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text"],
        })
        current_y += LABEL_HEIGHT + VERT_SEP
        password_width = WIDTH - HORI_MARGIN * 2 - TOGGLE_WIDTH - HORI_SEP
        add("edit_password", "Edit", HORI_MARGIN, current_y, password_width, EDIT_HEIGHT, {
            "Text": "", "EchoChar": ord("*"),
            "BackgroundColor": _UI["bg_input"],
        })
        add("btn_toggle", "Button", HORI_MARGIN + password_width + HORI_SEP, current_y,
            TOGGLE_WIDTH, EDIT_HEIGHT, {
                "Label": "Afficher",
                "FontHeight": _UI["font_small"],
            })

        current_y += EDIT_HEIGHT + VERT_SEP * 2
        # Separator
        add("line_before_btns", "FixedLine", HORI_MARGIN, current_y,
            WIDTH - HORI_MARGIN * 2, 2, {})
        current_y += VERT_SEP

        add("btn_ok", "Button", WIDTH - HORI_MARGIN - BUTTON_WIDTH * 2 - HORI_SEP, current_y,
            BUTTON_WIDTH, BUTTON_HEIGHT, {
                "PushButtonType": OK, "DefaultButton": True,
                "FontHeight": _UI["font_label"],
            })
        add("btn_cancel", "Button", WIDTH - HORI_MARGIN - BUTTON_WIDTH, current_y,
            BUTTON_WIDTH, BUTTON_HEIGHT, {
                "PushButtonType": CANCEL, "Label": "Annuler",
                "FontHeight": _UI["font_label"],
            })

        frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dialog.createPeer(create("com.sun.star.awt.Toolkit"), window)
        if window:
            ps = window.getPosSize()
            _x = ps.Width / 2 - WIDTH / 2
            _y = ps.Height / 2 - HEIGHT / 2
            dialog.setPosSize(_x, _y, 0, 0, POS)

        edit_login = dialog.getControl("edit_login")
        edit_password = dialog.getControl("edit_password")
        btn_toggle = dialog.getControl("btn_toggle")
        is_masked = {"value": True}

        class ToggleListener(unohelper.Base, XActionListener):
            def actionPerformed(self, event):
                is_masked["value"] = not is_masked["value"]
                try:
                    edit_password.getModel().EchoChar = ord("*") if is_masked["value"] else 0
                except Exception:
                    pass
                try:
                    btn_toggle.getModel().Label = "Afficher" if is_masked["value"] else "Masquer"
                except Exception:
                    pass
            def disposing(self, event):
                return

        try:
            btn_toggle.addActionListener(ToggleListener())
        except Exception:
            pass

        edit_login.setFocus()
        ok = dialog.execute()
        username = edit_login.getModel().Text.strip() if ok else ""
        password = edit_password.getModel().Text if ok else ""
        dialog.dispose()
        return username, password

    def settings_box(self,title="", x=None, y=None):
        """ Settings dialog with configurable backend options """
        WIDTH = 740
        HORI_MARGIN = 16
        VERT_MARGIN = 12
        BUTTON_WIDTH = 150
        BUTTON_HEIGHT = 34
        HORI_SEP = 10
        VERT_SEP = 8
        LABEL_HEIGHT = 22
        EDIT_HEIGHT = 28
        IMAGE_HEIGHT = 132
        EXTRA_BOTTOM = 60
        DESC_HEIGHT = EDIT_HEIGHT * 2
        TEST_ROW_HEIGHT = BUTTON_HEIGHT + VERT_SEP
        SECTION_PAD = 10  # inner padding for visual sections
        import uno
        from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
        from com.sun.star.awt.PushButtonType import OK, CANCEL
        from com.sun.star.util.MeasureUnit import TWIP
        ctx = uno.getComponentContext()
        def create(name):
            return ctx.getServiceManager().createInstanceWithContext(name, ctx)
        dialog = create("com.sun.star.awt.UnoControlDialog")
        dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
        dialog.setModel(dialog_model)
        try:
            dialog_model.BackgroundColor = _UI["bg"]
        except Exception:
            pass
        dialog.setVisible(False)
        dialog.setTitle(title or "MIrAI â€” ParamÃ¨tres")

        def _mask_value(value):
            try:
                text = str(value or "")
            except Exception:
                return ""
            if not text:
                return ""
            if len(text) <= 4:
                return "*" * len(text)
            return f"{text[:2]}***{text[-2:]}"

        def _log_launch_config():
            config_file_path = "unknown"
            package_config_path = os.path.abspath(os.path.join(_MIRAI_DIR, '..', '..', 'config.default.json'))
            user_exists = False
            user_size = -1
            package_exists = os.path.exists(package_config_path)
            package_size = os.path.getsize(package_config_path) if package_exists else -1
            try:
                path_settings = self.sm.createInstanceWithContext('com.sun.star.util.PathSettings', self.ctx)
                user_config_path = getattr(path_settings, "UserConfig")
                if user_config_path.startswith('file://'):
                    user_config_path = str(uno.fileUrlToSystemPath(user_config_path))
                config_file_path = os.path.join(user_config_path, "config.json")
                user_exists = os.path.exists(config_file_path)
                user_size = os.path.getsize(config_file_path) if user_exists else -1
            except Exception:
                pass

            system_prompt = self._get_config_from_file("systemPrompt", "")
            log_to_file(
                "Config loaded "
                f"path={config_file_path} user_exists={user_exists} user_size={user_size} "
                f"package_path={package_config_path} package_exists={package_exists} package_size={package_size} "
                f"llm_base_urls={self._get_config_from_file('llm_base_urls','')} "
                f"llm_api_tokens={_mask_value(self._get_config_from_file('llm_api_tokens',''))} "
                f"authHeaderName={self._get_config_from_file('authHeaderName','')} "
                f"authHeaderPrefix={self._get_config_from_file('authHeaderPrefix','')} "
                f"keycloakIssuerUrl={self._get_config_from_file('keycloakIssuerUrl','')} "
                f"keycloakRealm={self._get_config_from_file('keycloakRealm','')} "
                f"keycloakClientId={self._get_config_from_file('keycloakClientId','')} "
                f"systemPromptLen={len(str(system_prompt))} "
                f"telemetryEndpoint={self._get_config_from_file('telemetryEndpoint','')} "
                f"telemetryAuthorizationType={self._get_config_from_file('telemetryAuthorizationType','')} "
                f"telemetryKey={_mask_value(self._get_config_from_file('telemetryKey',''))} "
                f"bootstrap_url={self._get_config_from_file('bootstrap_url','')} "
                f"config_path={self._get_config_from_file('config_path','')} "
                f"enabled={self._get_config_from_file('enabled', False)} "
                f"llm_default_models={self._get_config_from_file('llm_default_models','')}"
            )

        _log_launch_config()

        def show_wait_dialog():
            wait_width = 300
            wait_height = 90
            wait_dialog = create("com.sun.star.awt.UnoControlDialog")
            wait_model = create("com.sun.star.awt.UnoControlDialogModel")
            wait_dialog.setModel(wait_model)
            try:
                wait_model.BackgroundColor = _UI["bg"]
            except Exception:
                pass
            wait_dialog.setVisible(False)
            wait_dialog.setTitle("MIrAI")
            wait_dialog.setPosSize(0, 0, wait_width, wait_height, SIZE)

            try:
                label_model = wait_model.createInstance("com.sun.star.awt.UnoControlFixedTextModel")
                wait_model.insertByName("wait_label", label_model)
                label_model.Label = "Contacte MIrAI..."
                label_model.NoLabel = True
                try:
                    label_model.FontHeight = _UI["font_label"]
                    label_model.TextColor = _UI["text"]
                except Exception:
                    pass
                wait_label = wait_dialog.getControl("wait_label")
                wait_label.setPosSize(20, 28, wait_width - 40, 24, POSSIZE)
            except Exception:
                wait_label = None

            frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
            window = frame.getContainerWindow() if frame else None
            toolkit = create("com.sun.star.awt.Toolkit")
            wait_dialog.createPeer(toolkit, window)
            if window:
                ps = window.getPosSize()
                _x = ps.Width / 2 - wait_width / 2
                _y = ps.Height / 2 - wait_height / 2
                wait_dialog.setPosSize(_x, _y, 0, 0, POS)
            wait_dialog.setVisible(True)
            return wait_dialog, wait_label, toolkit

        def animate_wait(label, toolkit, steps=3, delay=0.2):
            if not label or not toolkit:
                return
            for i in range(steps):
                try:
                    dots = "." * ((i % 3) + 1)
                    label.getModel().Label = f"Contacte MIrAI{dots}"
                    toolkit.processEventsToIdle()
                except Exception:
                    pass
                time.sleep(delay)

        wait_dialog, wait_label, wait_toolkit = show_wait_dialog()
        try:
            animate_wait(wait_label, wait_toolkit, steps=4, delay=0.15)
            endpoint_value = str(self.get_config("llm_base_urls","http://127.0.0.1:5000/api"))
            api_key_value = str(self.get_config("llm_api_tokens",""))
            log_to_file(f"Settings open: llm_api_tokens length={len(api_key_value)}")
            current_model = str(self._get_config_from_file("llm_default_models","")).strip()
            is_openwebui = True
            models, model_descriptions = self._fetch_models_info(endpoint_value, api_key_value, is_openwebui)
            if current_model and current_model not in models:
                models = [current_model] + models
            if not models and current_model:
                models = [current_model]
            log_to_file(f"Models loaded: {len(models)} -> {models}")
        finally:
            try:
                wait_dialog.setVisible(False)
                wait_dialog.dispose()
            except Exception:
                pass

        field_specs = [
            {"name": "endpoint", "label": "OWUI Endpoint:", "value": endpoint_value, "type": "text"},
            {"name": "api_key", "label": "Token OWUI:", "value": api_key_value, "type": "password"},
            {"name": "model", "label": "Model:", "value": current_model, "type": "list", "items": models},
        ]

        num_fields = len(field_specs)
        total_field_height = num_fields * (LABEL_HEIGHT + EDIT_HEIGHT + VERT_SEP * 2) + TEST_ROW_HEIGHT + (BUTTON_HEIGHT - LABEL_HEIGHT)
        desc_block_height = LABEL_HEIGHT + VERT_SEP + DESC_HEIGHT + VERT_SEP * 2
        HEIGHT = VERT_MARGIN * 2 + IMAGE_HEIGHT + VERT_SEP + total_field_height + desc_block_height + LABEL_HEIGHT + BUTTON_HEIGHT * 2 + VERT_SEP * 6 + EXTRA_BOTTOM
        dialog.setPosSize(0, 0, WIDTH, HEIGHT, SIZE)

        def add(name, type, x_, y_, width_, height_, props):
            try:
                model = dialog_model.createInstance("com.sun.star.awt.UnoControl" + type + "Model")
            except Exception as e:
                log_to_file(f"Dialog control type unsupported: name={name} type={type} error={str(e)}")
                return None
            try:
                dialog_model.insertByName(name, model)
            except Exception as e:
                log_to_file(f"Dialog insert failed: name={name} type={type} error={str(e)}")
                return None
            control = dialog.getControl(name)
            try:
                control.setPosSize(x_, y_, width_, height_, POSSIZE)
            except Exception as e:
                log_to_file(f"Dialog size failed: name={name} type={type} error={str(e)}")
            for key, value in props.items():
                try:
                    setattr(model, key, value)
                except Exception as e:
                    log_to_file(f"Dialog prop unsupported: control={name} type={type} prop={key} error={str(e)}")
            return control

        field_controls = {}
        current_y = VERT_MARGIN

        image_path = os.path.join(_MIRAI_DIR, "icons", "iassistant.png")
        if os.path.exists(image_path):
            try:
                image_url = uno.systemPathToFileUrl(image_path)
                available_width = WIDTH - HORI_MARGIN * 2
                image_width = int(min(available_width, IMAGE_HEIGHT * (1505.0 / 400.0)))
                image_x = HORI_MARGIN + int((available_width - image_width) / 2)
                img_splash = add("img_splash", "ImageControl", image_x, current_y,
                    image_width, IMAGE_HEIGHT, {
                        "ImageURL": image_url,
                        "Border": 0,
                        "ScaleImage": True
                    })

                # Make image clickable â†’ opens mirai website
                if img_splash:
                    class SplashClickListener(unohelper.Base, XMouseListener):
                        def __init__(self, outer):
                            self.outer = outer
                        def mousePressed(self, event):
                            try:
                                import webbrowser
                                webbrowser.open("https://mirai.interieur.gouv.fr")
                            except Exception as e:
                                log_to_file(f"Splash click open URL failed: {str(e)}")
                        def mouseReleased(self, event):
                            return
                        def mouseEntered(self, event):
                            return
                        def mouseExited(self, event):
                            return
                        def disposing(self, event):
                            return
                    try:
                        img_splash.addMouseListener(SplashClickListener(self))
                    except Exception:
                        pass

                current_y += IMAGE_HEIGHT + VERT_SEP
                # Separator after image
                add("line_after_image", "FixedLine", HORI_MARGIN, current_y,
                    WIDTH - HORI_MARGIN * 2, 2, {})
                current_y += VERT_SEP
                # Section header: Connexion
                add("section_connexion", "FixedText", HORI_MARGIN, current_y,
                    WIDTH - HORI_MARGIN * 2 - 90, LABEL_HEIGHT, {
                        "Label": "Connexion", "NoLabel": True,
                        "FontHeight": _UI["font_section"],
                        "TextColor": _UI["primary"],
                        "FontWeight": 150,
                    })
                proxy_btn_width = 80
                proxy_btn_height = LABEL_HEIGHT + 4
                proxy_btn_x = WIDTH - HORI_MARGIN - proxy_btn_width
                add("btn_proxy", "Button", proxy_btn_x, current_y - 2,
                    proxy_btn_width, proxy_btn_height, {
                        "Label": "Proxy",
                        "Name": "proxy_settings",
                        "Tabstop": True,
                        "Enabled": True,
                        "FontHeight": _UI["font_small"],
                        "TextColor": _UI["text_secondary"],
                    })
                current_y += LABEL_HEIGHT + VERT_SEP
            except Exception:
                pass
        api_key_plain_control = None
        for field in field_specs:
            label_name = f"label_{field['name']}"
            edit_name = f"edit_{field['name']}"
            label_width = WIDTH - HORI_MARGIN * 2
            if field.get("name") == "api_key":
                label_width -= (90 + HORI_SEP)
            add(label_name, "FixedText", HORI_MARGIN, current_y, label_width, LABEL_HEIGHT, {
                "Label": field["label"], "NoLabel": True,
                "FontHeight": _UI["font_label"],
                "TextColor": _UI["text"],
            })
            if field.get("name") == "api_key":
                add("toggle_api_key", "Button", HORI_MARGIN + label_width + HORI_SEP, current_y, 90, BUTTON_HEIGHT, {
                    "Label": "RÃ©vÃ©ler", "NoLabel": True,
                    "FontHeight": _UI["font_small"],
                })
            current_y += (BUTTON_HEIGHT if field.get("name") == "api_key" else LABEL_HEIGHT) + VERT_SEP
            if field.get("type") == "list":
                items = field.get("items") or []
                control = add(edit_name, "ListBox", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {
                    "StringItemList": tuple(items), "Dropdown": True,
                    "BackgroundColor": _UI["bg_input"],
                })
                if control:
                    try:
                        if field["value"]:
                            control.selectItem(field["value"], True)
                    except Exception:
                        pass
                    field_controls[field["name"]] = control
            else:
                props = {"Text": field["value"], "BackgroundColor": _UI["bg_input"]}
                if field.get("type") == "password":
                    props["EchoChar"] = ord("*")
                control = add(edit_name, "Edit", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT,
                    props)
                if control:
                    field_controls[field["name"]] = control
                if field.get("name") == "api_key":
                    api_key_plain_control = add("edit_api_key_plain", "Edit", HORI_MARGIN, current_y,
                        WIDTH - HORI_MARGIN * 2, EDIT_HEIGHT, {"Text": field["value"], "BackgroundColor": _UI["bg_input"]})
                    if api_key_plain_control:
                        try:
                            api_key_plain_control.setVisible(False)
                        except Exception:
                            pass
            current_y += EDIT_HEIGHT + VERT_SEP * 2
            if field.get("name") == "api_key":
                add("btn_test_token", "Button", HORI_MARGIN, current_y - VERT_SEP, 150, BUTTON_HEIGHT, {
                    "Label": "â™»ï¸ RafraÃ®chir le token", "Name": "test_token", "NoLabel": True,
                    "FontHeight": _UI["font_small"],
                })
                current_y += TEST_ROW_HEIGHT

        description_label = "Description du modÃ¨le :"
        add("label_model_desc", "FixedText", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
            "Label": description_label, "NoLabel": True,
            "FontHeight": _UI["font_label"],
            "TextColor": _UI["text_secondary"],
        })
        current_y += LABEL_HEIGHT + VERT_SEP

        add("edit_model_desc", "Edit", HORI_MARGIN, current_y, WIDTH - HORI_MARGIN * 2, DESC_HEIGHT, {
            "Text": "", "ReadOnly": True, "MultiLine": True,
            "BackgroundColor": _UI["bg_section"],
            "TextColor": _UI["text_secondary"],
            "FontHeight": _UI["font_body"],
            "Border": 0,
        })
        current_y += DESC_HEIGHT + VERT_SEP

        # Separator before status
        add("line_before_status", "FixedLine", HORI_MARGIN, current_y,
            WIDTH - HORI_MARGIN * 2, 2, {})
        current_y += VERT_SEP

        access_token = str(self._get_config_from_file("access_token", "")).strip()
        email = self._token_email(access_token, allow_network=False) if access_token else None
        anon_ok, auth_ok = self._api_status(endpoint_value, api_key_value, is_openwebui)

        def _status_style(anon_ok, auth_ok, email_value):
            if auth_ok:
                return ("ConnectÃ©", _UI["status_ok"])
            if anon_ok and not auth_ok:
                return ("Anonyme OK", _UI["status_warn"])
            if not anon_ok and not auth_ok and email_value is None:
                return ("Non testÃ©", _UI["status_neutral"])
            return ("Non accessible", _UI["status_fail"])

        status_label, status_color = _status_style(anon_ok, auth_ok, email)
        status_text = f"{status_label}" + (f" ({email})" if email else "")

        # Status section header
        add("section_status", "FixedText", HORI_MARGIN, current_y,
            WIDTH - HORI_MARGIN * 2, LABEL_HEIGHT, {
                "Label": "Ã‰tat de la connexion", "NoLabel": True,
                "FontHeight": _UI["font_section"],
                "TextColor": _UI["primary"],
                "FontWeight": 150,
            })
        current_y += LABEL_HEIGHT + VERT_SEP

        add("label_status_dot", "FixedText", HORI_MARGIN + 4, current_y,
            16, LABEL_HEIGHT, {"Label": "â—", "NoLabel": True, "TextColor": status_color,
                               "FontHeight": 12})
        add("label_status_text", "FixedText", HORI_MARGIN + 24, current_y,
            WIDTH - HORI_MARGIN * 2 - 24, LABEL_HEIGHT, {
                "Label": status_text, "NoLabel": True,
                "FontHeight": _UI["font_label"],
                "TextColor": _UI["text"],
            })
        current_y += LABEL_HEIGHT + VERT_SEP * 2

        # Separator before action buttons
        add("line_before_actions", "FixedLine", HORI_MARGIN, current_y,
            WIDTH - HORI_MARGIN * 2, 2, {})
        current_y += VERT_SEP + 4

        # Action buttons row
        keycloak_width = 120
        reload_width = 210
        add("btn_keycloak", "Button", HORI_MARGIN, current_y,
            keycloak_width, BUTTON_HEIGHT, {
                "Label": "ðŸ” Login SSO", "Name": "keycloak_login",
                "Tabstop": True, "Enabled": True, "NoLabel": True,
                "FontHeight": _UI["font_small"],
            })
        add("btn_reload_config", "Button", HORI_MARGIN + keycloak_width + HORI_SEP,
            current_y, reload_width, BUTTON_HEIGHT, {
                "Label": "ðŸ”„ Recharger la configuration", "Name": "reload_config",
                "Tabstop": True, "Enabled": True, "NoLabel": True,
                "FontHeight": _UI["font_small"],
            })
        current_y += BUTTON_HEIGHT + VERT_SEP * 2

        # OK / Cancel row - right-aligned
        ok_cancel_width = BUTTON_WIDTH
        add("btn_ok", "Button", WIDTH - HORI_MARGIN - ok_cancel_width * 2 - HORI_SEP, current_y,
            ok_cancel_width, BUTTON_HEIGHT, {
                "PushButtonType": OK, "DefaultButton": True, "Label": "Enregistrer",
                "FontHeight": _UI["font_label"],
            })
        add("btn_cancel", "Button", WIDTH - HORI_MARGIN - ok_cancel_width, current_y,
            ok_cancel_width, BUTTON_HEIGHT, {
                "PushButtonType": CANCEL, "Label": "Annuler",
                "FontHeight": _UI["font_label"],
            })
        dialog.setPosSize(0, 0, WIDTH, current_y + BUTTON_HEIGHT + 16, SIZE)

        frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
        window = frame.getContainerWindow() if frame else None
        dialog.createPeer(create("com.sun.star.awt.Toolkit"), window)
        if not x is None and not y is None:
            ps = dialog.convertSizeToPixel(uno.createUnoStruct("com.sun.star.awt.Size", x, y), TWIP)
            _x, _y = ps.Width, ps.Height
        elif window:
            ps = window.getPosSize()
            _x = ps.Width / 2 - WIDTH / 2
            _y = ps.Height / 2 - HEIGHT / 2
        dialog.setPosSize(_x, _y, 0, 0, POS)

        for field in field_specs:
            if field.get("type") == "list":
                continue
            control = field_controls[field["name"]]
            text_value = str(field["value"])
            control.setSelection(uno.createUnoStruct("com.sun.star.awt.Selection", 0, len(text_value)))

        field_controls["endpoint"].setFocus()

        status_dot_label = dialog.getControl("label_status_dot")
        status_text_label = dialog.getControl("label_status_text")
        model_desc_control = dialog.getControl("edit_model_desc")
        btn_keycloak = dialog.getControl("btn_keycloak")
        toggle_api_key = dialog.getControl("toggle_api_key")
        if not api_key_plain_control:
            api_key_plain_control = dialog.getControl("edit_api_key_plain")
        btn_reload_config = dialog.getControl("btn_reload_config")
        btn_proxy = dialog.getControl("btn_proxy")
        btn_test_token = dialog.getControl("btn_test_token")
        if not btn_reload_config:
            log_to_file("Reload config button not found in dialog")
        else:
            log_to_file("Reload config button created")

        def _read_api_key_value():
            try:
                if api_key_plain_control and api_key_plain_control.isVisible():
                    return str(api_key_plain_control.getModel().Text)
            except Exception:
                pass
            try:
                return str(field_controls["api_key"].getModel().Text)
            except Exception:
                return ""

        def _update_api_status_label(endpoint_val, api_key_val, email_value=None):
            anon_ok, auth_ok = self._api_status(endpoint_val, api_key_val, True)
            label, color = _status_style(anon_ok, auth_ok, email_value)
            status_text = label + (f" ({email_value})" if email_value else "")
            if status_dot_label:
                try:
                    status_dot_label.getModel().TextColor = color
                except Exception:
                    pass
            if status_text_label:
                try:
                    status_text_label.getModel().Label = status_text
                except Exception:
                    pass
            return anon_ok, auth_ok

        def _test_token_and_refresh():
            nonlocal model_descriptions
            try:
                endpoint_val = str(field_controls["endpoint"].getModel().Text)
            except Exception:
                endpoint_val = ""
            api_key_val = _read_api_key_value()
            effective_api_key = self._effective_api_token(api_key_val)
            log_to_file("Token test: start")
            conn_ok, conn_detail = self._endpoint_connectivity_status(endpoint_val, True)
            if not conn_ok:
                proxy_cfg = self._get_proxy_config()
                err = conn_detail.get("error", "inconnue")
                url = conn_detail.get("url", endpoint_val)
                if proxy_cfg.get("enabled"):
                    self._show_message(
                        "API",
                        "Endpoint OWUI injoignable via le proxy.\n\n"
                        f"URL testÃ©e: {url}\n"
                        f"DÃ©tail: {err}\n\n"
                        "VÃ©rifiez le proxy (bouton Proxy > Tester connexion)."
                    )
                else:
                    self._show_message(
                        "API",
                        "Endpoint OWUI injoignable.\n\n"
                        f"URL testÃ©e: {url}\n"
                        f"DÃ©tail: {err}"
                    )
                log_to_file(f"Token test: connectivity failed url={url} err={err}")
                return
            anon_ok, auth_ok = _update_api_status_label(endpoint_val, effective_api_key)
            if not auth_ok:
                self._show_message(
                    "API",
                    "Token invalide, absent, ou refusÃ©."
                )
                log_to_file("Token test: auth failed")
                return
            try:
                if endpoint_val.startswith("http"):
                    self.set_config("llm_base_urls", endpoint_val)
                if api_key_val:
                    self.set_config("llm_api_tokens", api_key_val)
                    log_to_file("Token test: token saved")
            except Exception:
                pass
            models, model_descriptions_local = self._fetch_models_info(endpoint_val, effective_api_key, True)
            if not models:
                self._show_message(
                    "API",
                    "Aucun modÃ¨le disponible (vÃ©rifiez l'endpoint et le token)."
                )
                log_to_file("Token test: models empty")
                return
            model_descriptions = model_descriptions_local
            model_control = field_controls.get("model")
            if model_control:
                try:
                    model_control.removeItems(0, model_control.getItemCount())
                except Exception:
                    pass
                try:
                    model_control.addItems(tuple(models), 0)
                except Exception:
                    pass
            selected = models[0]
            try:
                if model_control:
                    model_control.selectItem(selected, True)
            except Exception:
                pass
            try:
                self.set_config("llm_default_models", selected)
            except Exception:
                pass
            desc = model_descriptions.get(selected) or f"ID: {selected}"
            try:
                model_desc_control.getModel().Text = desc
            except Exception:
                pass
            log_to_file(f"Token test: ok, models={len(models)}")

        class SettingsActionListener(unohelper.Base, XActionListener):
            def __init__(self, outer, model_control, desc_control, descriptions, endpoint_control, api_key_control, api_key_plain_control, toggle_control):
                self.outer = outer
                self.model_control = model_control
                self.desc_control = desc_control
                self.descriptions = descriptions
                self.endpoint_control = endpoint_control
                self.api_key_control = api_key_control
                self.api_key_plain_control = api_key_plain_control
                self.toggle_control = toggle_control
                self.api_key_masked = True

            def actionPerformed(self, event):
                try:
                    source = getattr(event, "Source", None)
                except Exception:
                    source = None
                if source and self.toggle_control and source == self.toggle_control:
                    self.api_key_masked = not self.api_key_masked
                    try:
                        if self.api_key_plain_control:
                            if self.api_key_masked:
                                text = self.api_key_plain_control.getModel().Text
                                self.api_key_control.getModel().Text = text
                                self.api_key_plain_control.setVisible(False)
                                self.api_key_control.setVisible(True)
                            else:
                                text = self.api_key_control.getModel().Text
                                self.api_key_plain_control.getModel().Text = text
                                self.api_key_control.setVisible(False)
                                self.api_key_plain_control.setVisible(True)
                        else:
                            model = self.api_key_control.getModel()
                            model.EchoChar = ord("*") if self.api_key_masked else 0
                            current_text = model.Text
                            model.Text = current_text
                    except Exception:
                        pass
                    try:
                        self.toggle_control.getModel().Label = "RÃ©vÃ©ler" if self.api_key_masked else "Masquer"
                    except Exception:
                        pass
                    return
                try:
                    command = getattr(event, "ActionCommand", "") or ""
                except Exception:
                    command = ""
                if not command:
                    try:
                        if source:
                            command = getattr(source.getModel(), "Name", "") or ""
                    except Exception:
                        command = ""
                if not command:
                    log_to_file("SettingsActionListener: empty ActionCommand")
                if command == "keycloak_login":
                    config_data = self.outer._fetch_config() or {}
                    if not config_data:
                        log_to_file("Keycloak login: DM config unavailable, using local Keycloak settings fallback")
                    self.outer._clear_tokens()
                    access_token = self.outer._authorization_code_flow(config_data)
                    if access_token:
                        try:
                            self.outer._ensure_device_management_state_async()
                        except Exception as exc:
                            log_to_file(f"Post-login enroll scheduling failed: {str(exc)}")
                    email = self.outer._token_email(access_token, allow_network=False) if access_token else None
                    _update_api_status_label(
                        str(self.endpoint_control.getModel().Text) if self.endpoint_control else "",
                        _read_api_key_value(),
                        email_value=email
                    )
                elif command == "toggle_api_key":
                    self.api_key_masked = not self.api_key_masked
                    try:
                        if self.api_key_plain_control:
                            if self.api_key_masked:
                                text = self.api_key_plain_control.getModel().Text
                                self.api_key_control.getModel().Text = text
                                self.api_key_plain_control.setVisible(False)
                                self.api_key_control.setVisible(True)
                            else:
                                text = self.api_key_control.getModel().Text
                                self.api_key_plain_control.getModel().Text = text
                                self.api_key_control.setVisible(False)
                                self.api_key_plain_control.setVisible(True)
                        else:
                            model = self.api_key_control.getModel()
                            model.EchoChar = ord("*") if self.api_key_masked else 0
                            current_text = model.Text
                            model.Text = current_text
                    except Exception:
                        pass
                    try:
                        if self.toggle_control:
                            self.toggle_control.getModel().Label = "RÃ©vÃ©ler" if self.api_key_masked else "Masquer"
                    except Exception:
                        pass
                elif command == "test_token":
                    _test_token_and_refresh()
                elif command == "reload_config":
                    pass
                elif command == "proxy_settings":
                    try:
                        self.outer.proxy_settings_box("Proxy")
                    except Exception:
                        pass

        def _do_reload_config():
            log_to_file("Reload config: button clicked")
            cancel_flag = {"cancel": False}

            def _show_reload_dialog():
                try:
                    from com.sun.star.awt.PosSize import POS, SIZE, POSSIZE
                    ctx = uno.getComponentContext()
                    def create(name):
                        return ctx.getServiceManager().createInstanceWithContext(name, ctx)
                    dialog = create("com.sun.star.awt.UnoControlDialog")
                    dialog_model = create("com.sun.star.awt.UnoControlDialogModel")
                    dialog.setModel(dialog_model)
                    dialog.setVisible(False)
                    dialog.setTitle("MIrAI")
                    dialog.setPosSize(0, 0, 340, 110, SIZE)
                    try:
                        dialog_model.AlwaysOnTop = True
                    except Exception:
                        pass
                    try:
                        dialog_model.BackgroundColor = _UI["bg"]
                    except Exception:
                        pass

                    label_model = dialog_model.createInstance("com.sun.star.awt.UnoControlFixedTextModel")
                    dialog_model.insertByName("reload_label", label_model)
                    label_model.Label = "Connexion Ã  Mirai..."
                    label_model.NoLabel = True
                    try:
                        label_model.FontHeight = _UI["font_label"]
                        label_model.TextColor = _UI["text"]
                    except Exception:
                        pass
                    label = dialog.getControl("reload_label")
                    label.setPosSize(20, 24, 300, 24, POSSIZE)

                    btn_model = dialog_model.createInstance("com.sun.star.awt.UnoControlButtonModel")
                    dialog_model.insertByName("reload_cancel", btn_model)
                    btn_model.Label = "Annuler"
                    try:
                        btn_model.FontHeight = _UI["font_small"]
                    except Exception:
                        pass
                    btn = dialog.getControl("reload_cancel")
                    btn.setPosSize(120, 62, 100, 28, POSSIZE)

                    frame = create("com.sun.star.frame.Desktop").getCurrentFrame()
                    window = frame.getContainerWindow() if frame else None
                    toolkit = create("com.sun.star.awt.Toolkit")
                    dialog.createPeer(toolkit, window)
                    if window:
                        ps = window.getPosSize()
                        _x = ps.Width / 2 - 160
                        _y = ps.Height / 2 - 55
                        dialog.setPosSize(_x, _y, 0, 0, POS)
                    dialog.setVisible(True)
                    try:
                        toolkit.processEventsToIdle()
                    except Exception:
                        pass
                    log_to_file("Reload config dialog shown")
                    return dialog, label, btn, toolkit
                except Exception as e:
                    log_to_file(f"Reload config dialog failed: {str(e)}")
                    return None, None, None, None

            class CancelListener(unohelper.Base, XActionListener):
                def actionPerformed(self, event):
                    cancel_flag["cancel"] = True
                def disposing(self, event):
                    return

            dialog, label, btn, toolkit = _show_reload_dialog()
            if btn:
                try:
                    btn.addActionListener(CancelListener())
                except Exception:
                    pass

            result_holder = {"settings": None}

            def _worker():
                    result_holder["settings"] = self._refresh_config_to_local(cancel_flag=cancel_flag)

            worker = threading.Thread(target=_worker, daemon=True)
            worker.start()

            dots_i = 0
            while worker.is_alive():
                try:
                    if cancel_flag["cancel"]:
                        break
                    dots_i += 1
                    dots = "." * ((dots_i % 3) + 1)
                    if label:
                        label.getModel().Label = f"Connexion Ã  Mirai{dots}"
                    if toolkit:
                        toolkit.processEventsToIdle()
                except Exception:
                    pass
                time.sleep(0.2)

            if dialog:
                try:
                    dialog.setVisible(False)
                    dialog.dispose()
                except Exception:
                    pass

            if cancel_flag["cancel"]:
                log_to_file("Reload config: canceled by user")
                return

            settings = result_holder.get("settings")
            if not settings:
                self._show_message(
                    "Configuration",
                    "Impossible de recharger la configuration."
                )
                return
            try:
                endpoint_val = str(self.get_config("llm_base_urls", ""))
                api_key_val = str(self.get_config("llm_api_tokens", ""))
                model_val = str(self.get_config("llm_default_models", ""))
                is_openwebui = True
                models, model_descriptions_local = self._fetch_models_info(endpoint_val, api_key_val, is_openwebui)
                if not models:
                    self._show_message(
                        "API",
                        "Erreur lors de la rÃ©cupÃ©ration des modÃ¨les (vÃ©rifiez l'endpoint et le token)."
                    )
                if field_controls.get("endpoint"):
                    field_controls["endpoint"].getModel().Text = endpoint_val
                if field_controls.get("api_key"):
                    field_controls["api_key"].getModel().Text = api_key_val
                if field_controls.get("model"):
                    model_control = field_controls["model"]
                    try:
                        model_control.removeItems(0, model_control.getItemCount())
                    except Exception:
                        pass
                    if models:
                        try:
                            model_control.addItems(tuple(models), 0)
                        except Exception:
                            pass
                    if model_val:
                        try:
                            model_control.selectItem(model_val, True)
                        except Exception:
                            pass
                desc = model_descriptions_local.get(model_val) if models else model_descriptions.get(model_val)
                if not desc:
                    desc = f"ID: {model_val}" if model_val else "Aucune description disponible"
                model_desc_control.getModel().Text = desc
            except Exception:
                pass

        class ReloadActionListener(unohelper.Base, XActionListener):
            def __init__(self, outer, model_control, desc_control, descriptions, endpoint_control, api_key_control):
                self.outer = outer
                self.model_control = model_control
                self.desc_control = desc_control
                self.descriptions = descriptions
                self.endpoint_control = endpoint_control
                self.api_key_control = api_key_control

            def actionPerformed(self, event):
                _do_reload_config()

            def disposing(self, event):
                return

        listener = SettingsActionListener(
            self,
            field_controls.get("model"),
            model_desc_control,
            model_descriptions,
            field_controls.get("endpoint"),
            field_controls.get("api_key"),
            api_key_plain_control,
            toggle_api_key,
        )
        try:
            btn_keycloak.addActionListener(listener)
            log_to_file("Keycloak listener attached")
        except Exception as e:
            log_to_file(f"Keycloak listener attach failed: {str(e)}")
        try:
            btn_keycloak.getModel().ActionCommand = "keycloak_login"
        except Exception as e:
            log_to_file(f"Keycloak ActionCommand set failed: {str(e)}")
        if toggle_api_key:
            try:
                toggle_api_key.addActionListener(listener)
            except Exception:
                pass
            try:
                toggle_api_key.getModel().Name = "toggle_api_key"
            except Exception:
                pass

        if btn_test_token:
            try:
                btn_test_token.addActionListener(listener)
            except Exception:
                pass
            try:
                btn_test_token.getModel().ActionCommand = "test_token"
            except Exception:
                pass

        if btn_reload_config:
            try:
                btn_reload_config.addActionListener(
                    ReloadActionListener(
                        self,
                        field_controls.get("model"),
                        model_desc_control,
                        model_descriptions,
                        field_controls.get("endpoint"),
                        field_controls.get("api_key"),
                    )
                )
                log_to_file("Reload config action listener attached")
            except Exception as e:
                log_to_file(f"Reload config action listener attach failed: {str(e)}")
            try:
                btn_reload_config.getModel().ActionCommand = "reload_config"
            except Exception as e:
                log_to_file(f"Reload config ActionCommand set failed: {str(e)}")

        if btn_proxy:
            try:
                btn_proxy.addActionListener(listener)
            except Exception:
                pass
            try:
                btn_proxy.getModel().ActionCommand = "proxy_settings"
            except Exception:
                pass

        # Apply model selection after peer creation
        model_control = field_controls.get("model")
        if model_control:
            try:
                if current_model:
                    model_control.selectItem(current_model, True)
                selected = ""
                try:
                    selected = model_control.getSelectedItem()
                except Exception:
                    selected = current_model
                if not selected:
                    selected = current_model
                desc = model_descriptions.get(selected)
                if not desc:
                    desc = f"ID: {selected}"
                model_desc_control.getModel().Text = desc
            except Exception:
                pass

        if model_control:
            class ModelItemListener(unohelper.Base, XItemListener):
                def __init__(self, outer, control, desc_control, descriptions):
                    self.outer = outer
                    self.control = control
                    self.desc_control = desc_control
                    self.descriptions = descriptions

                def itemStateChanged(self, event):
                    try:
                        value = self.control.getSelectedItem()
                        if value:
                            self.outer.set_config("llm_default_models", value)
                            desc = self.descriptions.get(value)
                            if not desc:
                                desc = f"ID: {value}"
                            self.desc_control.getModel().Text = desc
                        else:
                            self.desc_control.getModel().Text = "Aucune description disponible"
                    except Exception:
                        pass

                def disposing(self, event):
                    return

            try:
                model_control.addItemListener(ModelItemListener(self, model_control, model_desc_control, model_descriptions))
            except Exception:
                pass

        if dialog.execute():
            result = {}
            for field in field_specs:
                control = field_controls[field["name"]]
                if field.get("type") == "list":
                    try:
                        selected = control.getSelectedItem()
                    except Exception:
                        selected = ""
                    if not selected:
                        selected = current_model
                    log_to_file(f"Model dialog selection text='{selected}' current='{current_model}'")
                    result[field["name"]] = selected
                    if selected:
                        self.set_config("llm_default_models", selected)
                else:
                    if field.get("name") == "api_key" and api_key_plain_control:
                        try:
                            if api_key_plain_control.isVisible():
                                control = api_key_plain_control
                        except Exception:
                            pass
                    control_text = control.getModel().Text
                    result[field["name"]] = control_text
        else:
            result = {}

        dialog.dispose()
        return result
