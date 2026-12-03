"""Explicit, account-bound privacy controls."""
from PySide6.QtWidgets import QCheckBox, QComboBox, QSpinBox, QHBoxLayout, QLabel, QDialogButtonBox
from .workspace_widgets import AccountDialog
from ..core.privacy import DEFAULTS, PROTECTIONS


class IncognitoDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Incognito Mode")
        self.notice.setText("Control AniPresence recording and sharing. This does not make you anonymous to websites, browsers or other applications.")
        profile = owner.controller.privacy.profile()
        self.enabled = QCheckBox("Enable Incognito for this account")
        self.enabled.setChecked(bool(profile.get("enabled"))); self.body.addWidget(self.enabled)
        self.checks = {}
        for key, label in PROTECTIONS.items():
            check = QCheckBox(label); check.setChecked(profile.get("rules", DEFAULTS).get(key, DEFAULTS[key]))
            self.checks[key] = check; self.body.addWidget(check)
        self.duration = QComboBox()
        for label, value in (("Until manually disabled", "manual"), ("Until current session ends", "session"),
                             ("Until application closes", "application"), ("15 minutes", 15), ("30 minutes", 30),
                             ("One hour", 60), ("Custom duration", "timed")):
            self.duration.addItem(label, value)
        self.minutes = QSpinBox(); self.minutes.setRange(1,1440); self.minutes.setValue(30); self.minutes.setSuffix(" minutes")
        row = QHBoxLayout(); row.addWidget(self.duration,1); row.addWidget(self.minutes); self.body.addLayout(row)
        self.minutes.setVisible(False)
        self.duration.currentIndexChanged.connect(lambda: self.minutes.setVisible(self.duration.currentData()=="timed"))
        duration = profile.get("duration", "manual")
        self.duration.setCurrentIndex(max(0, self.duration.findData(duration)))
        if duration == "timed":
            import time
            self.minutes.setValue(max(1, min(1440, int((profile.get("expires", 0)-time.time())/60)+1)))
        note = QLabel("Detection continues privately unless you explicitly disable it. Privacy transitions split measurements; private playback is never replayed into sync queues.")
        note.setWordWrap(True); self.body.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save); buttons.rejected.connect(self.reject); self.body.addWidget(buttons)

    def save(self):
        if not self.current_account():
            self.reject(); return
        duration = self.duration.currentData()
        minutes = duration if isinstance(duration,int) else self.minutes.value()
        self.owner.controller.set_incognito(self.enabled.isChecked(),
            {key: check.isChecked() for key,check in self.checks.items()},
            "timed" if isinstance(duration,int) else duration, minutes)
        self.accept()
