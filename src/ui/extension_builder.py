"""Guided Studio view. Browser access stays in the authenticated developer service."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QPlainTextEdit,
    QScrollArea, QVBoxLayout, QWidget,
)

from anipresence_sdk.builder import CLEANUP, FIELDS, READS, map_pick, preview
from anipresence_sdk.runtime import Runtime
from anipresence_sdk.validation import read_json

from .tasks import LatestTask


def _label(text):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


def _time(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}"


def _format_preview(report, sampled):
    result = report["result"] or {}
    lines = ["Live Bridge · query-free" + (" + clicked samples (draft)" if sampled else ""),
             "Matched" if result else "No match", ""]
    for field, label in FIELDS.items():
        if field != "players":
            lines.append(f"{label}: {result.get(field, '—')}")
    player = result.get("player") or report.get("available_player")
    if player:
        state = ("Ended" if player["ended"] else "Seeking" if player["seeking"]
                 else "Paused" if player["paused"] else "Playing")
        label = "Player" if result else "Available video (no detection)"
        lines += ["", f"{label}: {state} · {player['rate']:g}×",
                  "Current time: " + _time(player["position"]),
                  "Duration: " + _time(player["duration"])]
    else:
        lines.append("Player: unavailable")
    if result:
        lines.append(f"Configured confidence: {result['confidence']:.0%}")
    return "\n".join([*lines, "", "Rule checks", *report["diagnostics"]])


class BuilderPage(QWidget):
    """The editor is the single draft. Only an explicit save writes that draft."""
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.samples = {}
        self.epoch = 0
        self.task = LatestTask(self)
        self.task.completed.connect(self.completed)
        layout = QVBoxLayout(self)
        self.summary = _label("Create an HTML5 project or open a project folder to begin.")
        layout.addWidget(self.summary)
        setup = QHBoxLayout()
        self.enable = studio.button("Enable reviewed import", studio.enable_project)
        setup.addWidget(self.enable)
        setup.addWidget(studio.button("Find tabs", studio.find_targets))
        self.targets = QComboBox()
        self.targets.setAccessibleName("Builder browser tab")
        self.targets.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.targets.currentIndexChanged.connect(studio.targets.setCurrentIndex)
        setup.addWidget(self.targets, 1)
        self.live = QCheckBox("Live preview")
        self.live.toggled.connect(self.toggle)
        setup.addWidget(self.live)
        layout.addLayout(setup)

        columns = QHBoxLayout()
        left = QWidget()
        form = QFormLayout(left)
        form.setContentsMargins(0, 0, 8, 0)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        form.addRow(_label("1 · Choose a field, then click its public value in the browser."))
        self.field = QComboBox()
        for key, label in FIELDS.items():
            self.field.addItem(label, key)
        self.read = QComboBox()
        self.read.addItems(READS)
        self.cleanup = QComboBox()
        self.cleanup.addItems(list(CLEANUP))
        form.addRow("Field", self.field)
        self.mapping = _label("")
        form.addRow(self.mapping)
        form.addRow("Read", self.read)
        form.addRow("Keep", self.cleanup)
        self.hint = _label("")
        form.addRow(self.hint)
        self.pick = studio.button("Pick in browser", lambda: studio.pick_element(builder=True))
        buttons = QHBoxLayout()
        buttons.addWidget(self.pick)
        buttons.addWidget(studio.button("Cancel", studio.cancel_picker))
        form.addRow(buttons)
        self.selection = _label("")
        form.addRow(self.selection)
        self.use = studio.button("Use selection", self.apply)
        self.use.setObjectName("primaryAction")
        form.addRow(self.use)
        form.addRow(_label("2 · Repeat for other fields. Save, then reload the imported folder or import and enable again."))
        form.addRow(studio.button("Discard draft", studio.discard_draft))
        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(left)
        columns.addWidget(scroll, 1)
        right = QVBoxLayout()
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setAccessibleName("Live extension preview and rule diagnostics")
        self.output.setPlaceholderText("Select a matching tab and turn on Live preview. Only declared data and explicit picks are used.")
        right.addWidget(self.output, 1)
        right.addWidget(studio.button("Capture fixture for review…", self.review))
        columns.addLayout(right, 1)
        layout.addLayout(columns, 1)
        self.field.currentIndexChanged.connect(self.field_changed)
        self.read.currentIndexChanged.connect(self.clear_selection)
        self.field_changed()
        self.setEnabled(False)

    def project_loaded(self, runtime, editable):
        self.setEnabled(True)
        self.editable = editable
        self.capabilities = runtime.capabilities
        permissions = runtime.manifest["permissions"]
        hosts = ", ".join(sorted(runtime.domains))
        if permissions.get("embedded_domains"):
            hosts += " · Embedded: " + ", ".join(permissions["embedded_domains"])
        self.summary.setText(
            f"{runtime.manifest['id']} · {hosts} · {', '.join(sorted(runtime.capabilities))}\n" +
            ("Turn on Development mode → Import disabled → review permissions above → enable → find tabs."
             if editable else "Read-only package. Open its source folder to edit mappings."))
        self.field_changed()

    def field_changed(self):
        self.clear_selection()
        video = self.field.currentData() == "players"
        self.read.setEnabled(not video)
        self.cleanup.setEnabled(not video)
        self.cleanup.setCurrentIndex(0)
        self.read.setCurrentIndex(0)
        self.hint.setText("Pick a top-page video for time, duration, speed and pause state. Replaces all player selectors."
                          if video else "Adds the first choice. Keep label preserves specials like OVA 2.")
        if hasattr(self, "capabilities"):
            self.show_mapping()
            supported = "document.read" in self.capabilities and (not video or "player.read" in self.capabilities)
            self.pick.setEnabled(self.editable and supported)
            if not supported:
                self.hint.setText("Use the HTML5 starter. Picking requires document.read and video also requires player.read.")

    def show_mapping(self):
        field = self.field.currentData()
        try:
            rules = self.studio.draft_rules()
            if field == "players":
                sources = rules.get(field, ["video"] if "player.read" in self.capabilities else [])
            else:
                sources = [row["key"] if row["source"] == "selector" else row["source"]
                           for row in rules.get(field, [])]
            self.mapping.setText("Sources: " + (" → ".join(sources) or "None"))
        except (ValueError, TypeError, KeyError, AttributeError):
            self.mapping.setText("Check your Advanced draft.")

    def clear_selection(self):
        self.selection.clear()
        self.use.setEnabled(False)

    def show_pick(self, pick):
        self.field.setCurrentIndex(self.field.findData(pick["field"]))
        self.read.setCurrentText(pick["attribute"])
        sample = pick["text"][:120] if pick["field"] != "players" else "HTML5 video"
        self.selection.setText(f"{pick['selector']} · {pick['matches']} match(es)\n" +
                               ("Pick a more specific element." if pick["matches"] != 1 else sample or "Empty. Try another read."))
        self.use.setEnabled(pick["matches"] == 1 and bool(sample.strip()))

    def apply(self):
        studio = self.studio
        pick = studio.picked
        if (not pick or studio.task.running or not studio.current_account() or not self.use.isEnabled()
                or not studio.owner.controller.extension_developer.valid_capture(pick)):
            self.clear_selection()
            return
        try:
            rules = map_pick(read_json(studio.files["manifest.json"]), studio.draft_rules(), pick,
                             self.cleanup.currentText())
        except ValueError as exc:
            studio.notice.setText(str(exc))
            return
        self.samples[pick["field"]] = pick
        studio.set_rule_draft(rules)
        self.show_mapping()
        self.clear_selection()
        studio.notice.setText("Draft updated. Clicked samples are frozen until you save and activate the new rules.")
        if not self.live.isChecked():
            self.live.setChecked(True)
        else:
            self.toggle(True)

    def review(self):
        if self.studio.editor.document().isModified():
            self.studio.notice.setText("Save and activate the draft before capturing a fixture.")
            return
        self.studio.tabs.setCurrentWidget(self.studio.inspection)
        self.studio.capture_snapshot()

    def reset(self):
        if self.live.isChecked():
            self.live.setChecked(False)
        else:
            self.toggle(False)
        self.samples.clear()
        self.clear_selection()

    def toggle(self, enabled):
        self.epoch += 1
        self.task.cancel_pending()
        self.output.clear()
        if enabled:
            self.tick()

    def tick(self):
        studio = self.studio
        if (not self.live.isChecked() or self.task.running or studio.task.running
                or not studio.current_account() or studio.cancel.is_set()):
            return
        if not studio.targets.currentData():
            self.live.setChecked(False)
            studio.notice.setText("Find an authorized tab first.")
            return
        service = studio.owner.controller.extension_developer
        tab, binding = studio.target()
        generation = studio.generation
        installed = studio.runtime
        try:
            rules = studio.draft_rules()
        except ValueError as exc:
            self.output.setPlainText(str(exc))
            return
        samples = tuple(self.samples.values())

        def work():
            capture = service.capture(installed.manifest["id"], installed.plan_id, tab, generation, binding=binding)
            fixture = capture["fixture"]
            draft = Runtime(installed.manifest, rules, fixture["settings"])
            report = preview(draft, fixture["context"], samples)
            return {"capture": capture, "text": _format_preview(report, bool(samples))}

        self.task.submit(self.epoch, work)

    def completed(self, epoch, result):
        studio = self.studio
        if epoch != self.epoch or studio.cancel.is_set() or not studio.current_account():
            return
        if "error" in result or not studio.owner.controller.extension_developer.valid_capture(result["capture"], refresh=False):
            self.live.setChecked(False)
            studio.notice.setText(result.get("error", "Page authorization changed. Find tabs again."))
            return
        if self.output.toPlainText() != result["text"]:
            bar = self.output.verticalScrollBar()
            old = bar.value()
            self.output.setPlainText(result["text"])
            bar.setValue(old)
