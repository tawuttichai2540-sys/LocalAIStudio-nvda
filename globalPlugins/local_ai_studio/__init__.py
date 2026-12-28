"""NVDA Global Plugin for Local AI Studio."""

from __future__ import annotations

import wx
import globalPluginHandler
import gui
import ui
from scriptHandler import script

from .studio_core import LocalAIStudioFrame


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    scriptCategory = "Local AI Studio"

    def __init__(self) -> None:
        super().__init__()
        self._frame: LocalAIStudioFrame | None = None
        self._tools_menu = gui.mainFrame.sysTrayIcon.toolsMenu
        self._menu_item = self._tools_menu.Append(
            wx.ID_ANY,
            "&Local AI Studio...\tNVDA+Shift+A",
            "Open Local AI Studio Code Editor & AI Assistant",
        )
        gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, self._on_menu, self._menu_item)

    def _open_studio(self) -> None:
        if self._frame is not None:
            try:
                if self._frame.IsShown():
                    self._frame.Iconize(False)
                    self._frame.Raise()
                    self._frame.SetFocus()
                    return
            except RuntimeError:
                self._frame = None

        self._frame = LocalAIStudioFrame()
        self._frame.Bind(wx.EVT_CLOSE, self._on_frame_close)
        self._frame.Show()
        self._frame.Raise()

    def _on_frame_close(self, event: wx.CloseEvent) -> None:
        self._frame = None
        event.Skip()

    def _on_menu(self, _event: wx.CommandEvent) -> None:
        wx.CallAfter(self._open_studio)

    @script(
        description="Open Local AI Studio window",
        gesture="kb:NVDA+shift+a",
    )
    def script_openLocalAIStudio(self, _gesture) -> None:
        wx.CallAfter(self._open_studio)

    def terminate(self) -> None:
        try:
            self._tools_menu.Remove(self._menu_item)
        except Exception:
            pass
        if self._frame is not None:
            try:
                self._frame.Destroy()
            except Exception:
                pass
            self._frame = None
        super().terminate()
