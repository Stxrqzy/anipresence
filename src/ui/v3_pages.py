"""Activity log and event details."""
import csv
import time
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QDialog,
)
from .anime_list import AnimeDelegate


def label(text, name="subLabel"):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setWordWrap(True)
    return widget


def button(text, slot):
    widget = QPushButton(text)
    widget.setObjectName("ghost")
    widget.clicked.connect(slot)
    return widget


def combo(items):
    widget = QComboBox()
    widget.addItems(items)
    widget.setMinimumContentsLength(8)
    widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    return widget


def card(title):
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18,16,18,16)
    layout.setSpacing(12)
    layout.addWidget(label(title, "cardHeading"))
    return frame, layout


class ActivityPanel(QWidget):
    clear_requested = Signal()
    technical_requested = Signal()
    PAGE_SIZE = 40

    def __init__(self, journal):
        super().__init__()
        self.journal = journal
        self.page = 0
        self.filtered = []
        layout = QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(14)
        layout.addWidget(label("Activity log", "pageTitle"))
        top=QGridLayout();self.top=top
        self.summary=label("Your activity at a glance","cardHeading");top.addWidget(self.summary,0,0)
        self.pause=button("Pause feed",self.toggle_pause);self.pause.setCheckable(True);top.addWidget(self.pause,0,1)
        self.technical=button("Technical log",self.technical_requested.emit);top.addWidget(self.technical,0,2)
        top.setColumnStretch(0,1)
        layout.addLayout(top)
        filters = QGridLayout()
        self.filters = filters
        self.search = QLineEdit(); self.search.setPlaceholderText("Search activity…"); self.search.setClearButtonEnabled(True)
        self.kind = combo(["All types", "Playback", "Progress", "Account", "Connection", "Setting", "System"])
        self.period = combo(["All time", "Last 7 days", "Last 30 days"])
        self.filter_controls = [self.search,self.kind,self.period,button("Clear",self.clear_requested.emit),button("Export CSV",self.export)]
        for i,control in enumerate(self.filter_controls):filters.addWidget(control,0,i)
        layout.addLayout(filters)
        self.body = QHBoxLayout()
        frame, table_layout = card("Activity timeline")
        self.table = QTableWidget(0,5)
        self.table.setObjectName("activityTable")
        self.table.setHorizontalHeaderLabels(["Time", "Type", "Anime", "Episode", "Status"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        self.table.setItemDelegate(AnimeDelegate(self.table))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setColumnWidth(0,130);self.table.setColumnWidth(1,100)
        self.table.setColumnHidden(2,True);self.table.setColumnHidden(3,True)
        self.table.setHorizontalHeaderLabels(["When","Category","Anime","Episode","Event"])
        self.table.horizontalHeader().setSectionResizeMode(4,QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(64)
        self.table.setWordWrap(False)
        table_layout.addWidget(self.table, 1)
        footer = QHBoxLayout(); self.count = label("")
        self.previous = button("Previous", lambda:self.turn(-1)); self.next = button("Next", lambda:self.turn(1))
        footer.addWidget(self.count,1); footer.addWidget(self.previous); footer.addWidget(self.next)
        table_layout.addLayout(footer)
        self.details, detail_layout = card("Event details")
        self.details.setMinimumWidth(220); self.details.setMaximumWidth(290)
        self.detail_title = label("Select an event", "cardHeading")
        self.detail_body = label("Connection, playback and app events appear here.")
        self.detail_body.setTextFormat(Qt.PlainText)
        self.detail_body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        detail_layout.addWidget(self.detail_title); detail_layout.addWidget(self.detail_body); detail_layout.addStretch()
        detail_layout.addWidget(button("Copy event",self.copy_event))
        self.body.addWidget(frame, 1); self.body.addWidget(self.details)
        layout.addLayout(self.body, 1)
        self.table.itemSelectionChanged.connect(self.show_details)
        self.table.itemActivated.connect(self.open_event)
        self.search.textChanged.connect(self.reset)
        self.kind.currentIndexChanged.connect(self.reset)
        self.period.currentIndexChanged.connect(self.reset)
        self.refresh()

    def reset(self, *_): self.page = 0; self.refresh()
    def turn(self, amount): self.page += amount; self.refresh()

    def toggle_pause(self):
        self._paused_entries=list(self.journal.entries) if self.pause.isChecked() else None
        self.pause.setText("Resume feed" if self.pause.isChecked() else "Pause feed")
        self.refresh()

    def copy_event(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.detail_title.text()+"\n"+self.detail_body.text())

    def refresh(self):
        source=getattr(self,"_paused_entries",None)
        if source is None:source=self.journal.entries
        current=self.table.item(self.table.currentRow(),0)
        selected=(current.data(Qt.UserRole) or {}).get("time") if current else None
        query = self.search.text().casefold().strip()
        days = (None,7,30)[self.period.currentIndex()]
        cutoff = time.time()-days*86400 if days else 0
        self.filtered = [e for e in reversed(source) if
            query in f"{e.get('message','')} {e.get('title','')} {e.get('type','')}".casefold()
            and (self.kind.currentIndex()==0 or e.get("type")==self.kind.currentText()) and e["time"]>=cutoff]
        self.page = min(max(0,self.page), max(0,(len(self.filtered)-1)//self.PAGE_SIZE))
        today=datetime.now().date()
        recent=[e for e in source if datetime.fromtimestamp(e["time"]).date()==today]
        issues=sum(any(word in e.get("message","").lower() for word in ("failed","error","unavailable","disconnected")) for e in recent)
        self.summary.setText(f"{len(recent)} events today · {issues} issue event"+("" if issues==1 else "s"))
        entries = self.filtered[self.page*self.PAGE_SIZE:(self.page+1)*self.PAGE_SIZE]
        self.table.setRowCount(len(entries))
        for row,e in enumerate(entries):
            values = [datetime.fromtimestamp(e["time"]).strftime("%b %d, %H:%M"), e.get("type","System"),
                      e.get("title") or "—", str(e.get("episode") or "—"),
                      (e.get("title","")+(" · Episode "+str(e["episode"]) if e.get("episode") else "")+"\n" if e.get("title") else "")+e.get("message","")]
            for col,value in enumerate(values):
                item = QTableWidgetItem(value); item.setToolTip(value); item.setData(Qt.UserRole,e)
                self.table.setItem(row,col,item)
        self.count.setText(f"{self.page*self.PAGE_SIZE+1 if entries else 0}–{self.page*self.PAGE_SIZE+len(entries)} of {len(self.filtered)} events")
        self.previous.setEnabled(self.page>0); self.next.setEnabled((self.page+1)*self.PAGE_SIZE<len(self.filtered))
        if entries:
            self.table.selectRow(next((i for i,e in enumerate(entries) if e["time"]==selected),0))
            self.show_details()
        else: self.detail_title.setText("No matching events"); self.detail_body.setText("Try another search or date range.")

    def show_details(self):
        row = self.table.currentRow()
        item = self.table.item(row,0)
        if item is None: return
        e = item.data(Qt.UserRole)
        self.detail_title.setText(e.get("title") or e.get("type","Event"))
        self.detail_body.setText(f"{datetime.fromtimestamp(e['time']):%b %d, %Y · %H:%M}\n\n{e.get('message','')}\n\n"
                                f"Type: {e.get('type','System')}\nEpisode: {e.get('episode') or '—'}\nAccount: {e.get('account') or 'Default'}")

    def open_event(self,*_):
        if self.table.currentRow()<0:return
        self.show_details()
        dialog=QDialog(self);dialog.setWindowTitle("Event details");dialog.resize(420,320)
        body=QVBoxLayout(dialog);body.addWidget(label(self.detail_title.text(),"cardHeading"))
        content=label(self.detail_body.text());content.setTextFormat(Qt.PlainText)
        content.setTextInteractionFlags(Qt.TextSelectableByMouse);body.addWidget(content,1)
        body.addWidget(button("Copy event",self.copy_event))
        body.addWidget(button("Close",dialog.accept));dialog.exec()

    def export_to(self, path):
        with open(path,"w",encoding="utf-8-sig",newline="") as file:
            writer = csv.writer(file); writer.writerow(["Time","Type","Anime","Episode","Message","Account"])
            for e in self.filtered:
                values = [datetime.fromtimestamp(e["time"]).isoformat(),e.get("type",""),e.get("title",""),
                          e.get("episode",""),e.get("message",""),e.get("account","")]
                writer.writerow(["'"+str(v) if str(v).startswith(("=","+","-","@")) else v for v in values])

    def export(self):
        path,_ = QFileDialog.getSaveFileName(self,"Export activity","AniPresence-activity.csv","CSV files (*.csv)")
        if path:
            try: self.export_to(path)
            except OSError as exc: self.detail_body.setText(f"Could not export activity: {exc}")

    def resizeEvent(self,event):
        for widget in (self.summary,self.pause,self.technical):self.top.removeWidget(widget)
        if self.width()<650:
            self.top.addWidget(self.summary,0,0,1,2)
            self.top.addWidget(self.pause,1,0);self.top.addWidget(self.technical,1,1)
        else:
            self.top.addWidget(self.summary,0,0);self.top.addWidget(self.pause,0,1);self.top.addWidget(self.technical,0,2)
        for control in self.filter_controls:self.filters.removeWidget(control)
        if self.width()<650:
            self.filters.addWidget(self.search,0,0,1,2)
            for i,control in enumerate(self.filter_controls[1:]):self.filters.addWidget(control,1+i//2,i%2)
        elif self.width()<900:
            self.filters.addWidget(self.search,0,0,1,4)
            for i,control in enumerate(self.filter_controls[1:]):self.filters.addWidget(control,1,i)
        else:
            for i,control in enumerate(self.filter_controls):self.filters.addWidget(control,0,i)
        self.details.setVisible(self.width()>=950)
        self.table.setColumnHidden(1,self.width()<650)
        self.table.setColumnHidden(3,True)
        super().resizeEvent(event)
