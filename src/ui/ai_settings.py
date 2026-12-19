"""Per-profile opt-in; keys never enter the portable taste profile."""
import time
import webbrowser

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
)

from ..anime.recommendation_engine import DEFAULTS, MODELS, call_gemini
from ..credentials import CredentialError
from .discover import save_taste, taste_preferences
from .tasks import LatestTask


class AISettings(QFrame):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setObjectName("card")
        layout = QGridLayout(self)
        self.enabled = QCheckBox("Enable Gemini for this profile")
        layout.addWidget(self.enabled, 0, 0, 1, 3)
        self.model = QComboBox()
        self.model.addItems(MODELS)
        layout.addWidget(self.model, 0, 3)
        disclosure = QLabel("Optional · For you sends Google selected AniList titles, IDs, ratings, list status, "
                            "rewatches, themes, studios, public favorites, recent interests, feedback and candidate metadata. "
                            "No private notes, browsing links or account names. Free-tier data may improve Google's "
                            "products. Your key's quota and billing apply. Incognito uses local ranking.")
        disclosure.setWordWrap(True)
        layout.addWidget(disclosure, 1, 0, 1, 4)
        self.key = QLineEdit()
        self.key.setPlaceholderText("Gemini API key · protected by Windows")
        self.key.setMaxLength(256)
        layout.addWidget(self.key, 2, 0, 1, 3)
        self.reveal = QPushButton("Show")
        self.reveal.setCheckable(True)
        self.reveal.toggled.connect(self.set_visible_key)
        layout.addWidget(self.reveal, 2, 3)
        for i, (text, action) in enumerate((
                ("Test connection", self.test), ("Clear key", self.clear_key),
                ("Google AI Studio", lambda: webbrowser.open("https://aistudio.google.com/apikey")),
                ("Clear cache", self.clear_cache))):
            button = QPushButton(text)
            button.clicked.connect(action)
            layout.addWidget(button, 3, i)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status, 4, 0, 1, 4)
        self.last = QLabel()
        layout.addWidget(self.last, 5, 0, 1, 4)
        self.weights = {}
        for i, (name, caption) in enumerate(zip(DEFAULTS, ("Genres", "Themes & tags", "Studios", "Ratings",
                                                         "Popularity", "Recency", "Series length", "Diversity"))):
            spin = QSpinBox()
            spin.setRange(0, 200)
            spin.setSuffix("%")
            spin.setAccessibleName(caption)
            self.weights[name] = spin
            layout.addWidget(QLabel(caption), 6+i//2, 2*(i % 2))
            layout.addWidget(spin, 6+i//2, 2*(i % 2)+1)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("Excluded AniList tags, separated by commas")
        layout.addWidget(self.tags, 10, 0, 1, 4)
        reset = QPushButton("Reset weights")
        reset.clicked.connect(lambda: self.set_weights({}))
        layout.addWidget(reset, 11, 0, 1, 2)
        save = QPushButton("Save recommendations")
        save.clicked.connect(self.save)
        layout.addWidget(save, 11, 2, 1, 2)
        self.task = LatestTask(self)
        self.task.completed.connect(self.tested)
        self.revision = 0
        self.key.textChanged.connect(self.invalidate_test)
        self.model.currentIndexChanged.connect(self.invalidate_test)
        self.load()

    def invalidate_test(self, *_):
        self.revision += 1
        self.status.setText("Not tested")

    def set_visible_key(self, on):
        self.key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        self.reveal.setText("Hide" if on else "Show")

    def hideEvent(self, event):
        self.reveal.setChecked(False)
        super().hideEvent(event)

    def set_weights(self, values):
        for name, spin in self.weights.items():
            spin.setValue(values.get(name, DEFAULTS[name]))

    def load(self):
        self.invalidate_test()
        self.account = self.owner.controller.active_anilist_account.casefold()
        config = self.owner.cfg.data
        settings = config.recommendation_settings.get(self.account, {})
        self.set_visible_key(False)
        self.reveal.setChecked(False)
        self.key.setText(config.gemini_keys.get(self.account, ""))
        self.model.setCurrentText(settings.get("model", MODELS[0]))
        self.enabled.setChecked(bool(settings.get("enabled")))
        prefs = taste_preferences(self.owner)
        self.set_weights(prefs.get("weights", {}))
        self.tags.setText(", ".join(prefs.get("avoid_tags", [])))
        self.status.setText("Configured · not tested" if self.key.text() else "Local engine · no API key")
        self.show_last(settings)

    def show_last(self, settings):
        when = settings.get("generated")
        self.last.setText("Last generation: " + (time.strftime("%Y-%m-%d %H:%M", time.localtime(when))
                          + " · " + settings.get("provider", "") if when else "Never"))

    def generated(self, result):
        settings = dict(self.owner.cfg.data.recommendation_settings)
        item = dict(settings.get(self.account, {}), generated=result["generated"], provider=result["provider"])
        self.show_last(item)
        self.status.setText(result["note"])
        settings[self.account] = item
        if not self.owner.cfg.credential_error:
            self.owner.cfg.set(recommendation_settings=settings)

    def test(self):
        key, model = self.key.text().strip(), self.model.currentText()
        if not key or self.owner.controller.privacy.active() or self.owner.cfg.data.privacy_mode:
            self.status.setText("Enter a key and exit Incognito to test.")
            return
        if not self.task.running:
            self.status.setText("Testing model access…")
            self.task.submit(self.revision, lambda: call_gemini(key, model)[1])

    def tested(self, token, result):
        if token == self.revision:
            self.status.setText(result)

    def clear_cache(self):
        self.owner._browse.engine.clear(self.account)
        self.owner._browse.invalidate_personal(refresh=False)
        self.status.setText("Recommendation cache cleared.")

    def clear_key(self):
        self.key.clear()
        self.enabled.setChecked(False)
        self.save()

    def save(self):
        if self.account != self.owner.controller.active_anilist_account.casefold():
            self.load()
            return
        keys = dict(self.owner.cfg.data.gemini_keys)
        keys.pop(self.account, None)
        if self.key.text().strip():
            keys[self.account] = self.key.text().strip()
        settings = dict(self.owner.cfg.data.recommendation_settings)
        settings[self.account] = dict(settings.get(self.account, {}), enabled=self.enabled.isChecked(),
                                      model=self.model.currentText())
        prefs = dict(taste_preferences(self.owner), weights={k: v.value() for k, v in self.weights.items()},
                     avoid_tags=[s.strip()[:60] for s in self.tags.text().split(",") if s.strip()][:40])
        try:
            self.owner.cfg.set(gemini_keys=keys, recommendation_settings=settings)
            save_taste(self.owner, prefs)
        except (CredentialError, OSError):
            self.status.setText("Could not save protected settings.")
            return
        self.reveal.setChecked(False)
        self.clear_cache()
        self.status.setText("Saved · Gemini enabled" if self.account in keys and self.enabled.isChecked()
                            else "Saved · local engine")
