"""Seasonal spotlight and editable, account-scoped taste preferences."""
import webbrowser
from datetime import datetime
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QListWidget, QListWidgetItem, QDialogButtonBox
from .details import Hero, text


def taste_preferences(window):
    return window.cfg.data.taste_profiles.get(window.controller.active_anilist_account.casefold(),{})


def save_taste(window,preferences):
    profiles=dict(window.cfg.data.taste_profiles)
    profiles[window.controller.active_anilist_account.casefold()]=preferences
    window.cfg.set(taste_profiles=profiles)
    if hasattr(window,"_companion"):window._companion.preferences_changed()


class TasteDialog(QDialog):
    def __init__(self,window,genres,initial=None,title="Your anime taste"):
        super().__init__(window);self.setWindowTitle(title);self.resize(550,460)
        owner = window if hasattr(window, "controller") else window.owner
        self.account_generation = owner.controller._account_generation
        self.account_timer = QTimer(self); self.account_timer.setInterval(500)
        self.account_timer.timeout.connect(lambda: self.reject()
                                          if owner.controller._account_generation != self.account_generation else None)
        self.account_timer.start()
        body=QVBoxLayout(self)
        body.addWidget(text("Shape your recommendations","cardHeading"))
        body.addWidget(text("Favorite genres strengthen matches. Avoided genres are excluded. Ratings and dropped titles also influence your taste."))
        row=QHBoxLayout();self.lists={}
        preferences=taste_preferences(window) if initial is None else initial
        for key,title in (("favorite_genres","Favorites"),("avoid_genres","Avoid")):
            col=QVBoxLayout();col.addWidget(text(title));box=QListWidget()
            for genre in genres:
                item=QListWidgetItem(genre);item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if genre in preferences.get(key,[]) else Qt.Unchecked);box.addItem(item)
            self.lists[key]=box;col.addWidget(box);row.addLayout(col)
        body.addLayout(row)
        reset=QPushButton("Reset recommendation feedback")
        self.reset_feedback=False
        reset.clicked.connect(lambda:(setattr(self,"reset_feedback",True),reset.setText("Feedback will be reset")))
        body.addWidget(reset)
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);body.addWidget(buttons)

    def preferences(self,previous):
        result=dict(previous)
        for key,box in self.lists.items():
            result[key]=[box.item(i).text() for i in range(box.count()) if box.item(i).checkState()==Qt.Checked]
        result["favorite_genres"]=[g for g in result["favorite_genres"] if g not in result["avoid_genres"]]
        if self.reset_feedback:result["feedback"]={}
        return result


class DiscoverSpotlight(Hero):
    def __init__(self,panel):
        super().__init__();self.panel=panel;self.entry={};self.setMinimumHeight(150)
        body=QVBoxLayout(self);body.setContentsMargins(20,16,20,16);body.setSpacing(8)
        self.title=text("Discover your next favorite","cardHeading");body.addWidget(self.title)
        self.description=text();body.addWidget(self.description)
        self.description.setTextFormat(Qt.PlainText)
        row=QGridLayout();self.actions=row
        self.details=QPushButton("View details");self.details.setObjectName("primaryAction")
        self.details.clicked.connect(lambda:self.window()._open_anime(self.entry))
        self.trailer=QPushButton("Watch trailer");self.trailer.clicked.connect(self.open_trailer)
        self.studio=QPushButton();self.studio.clicked.connect(lambda:self.panel.open_collection(studio=(self.entry.get("studios") or [""])[0]))
        self.like=QPushButton("More like this");self.like.clicked.connect(lambda:self.panel.feedback(self.entry,"more"))
        self.dismiss=QPushButton("Not interested");self.dismiss.clicked.connect(lambda:self.panel.feedback(self.entry,"hide"))
        from PySide6.QtWidgets import QMenu
        self.extra = QPushButton("Feedback")
        menu = QMenu(self.extra)
        for caption, vote in (("Interested","like"),("Already watched","watched"),
                              ("Show fewer like this","less"),("Hide recommendation","dismiss")):
            menu.addAction(caption).triggered.connect(lambda checked=False,v=vote:self.panel.feedback(self.entry,v))
        self.extra.setMenu(menu)
        self.buttons=(self.details,self.trailer,self.studio,self.like,self.dismiss,self.extra)
        for i,button in enumerate(self.buttons):row.addWidget(button,0,i)
        body.addLayout(row);self.hide()

    def show_entry(self,entry):
        self.entry=entry;self.url=entry.get("banner_url") or entry.get("cover") or ""
        self.title.setText(entry.get("title") or "")
        caption=entry.get("suggestion_reason") or (entry.get("description") or "")[:160]
        if entry.get("airing_at"):
            caption=f"Episode {entry.get('next_episode','?')} · {datetime.fromtimestamp(entry['airing_at']):%a %d %b, %H:%M} local\n"+caption
        self.description.setText(caption or " · ".join(entry.get("genres") or []))
        self.trailer.setVisible(bool(entry.get("trailer_url")))
        studios=entry.get("studios") or [];self.studio.setVisible(bool(studios))
        self.studio.setText(studios[0] if studios else "Studio")
        personal=self.panel.discovery_mode=="personal"
        self.like.setVisible(personal);self.dismiss.setVisible(personal)
        self.extra.setVisible(personal)
        self.setVisible(personal or getattr(self.panel,"cinema",False));self.reflow();self.update()

    def open_trailer(self):
        url=self.entry.get("trailer_url") or ""
        if url.startswith(("https://www.youtube.com/watch?v=","https://www.dailymotion.com/video/")):webbrowser.open(url)

    def resizeEvent(self,event):
        self.reflow()
        super().resizeEvent(event)

    def reflow(self):
        for button in self.buttons:self.actions.removeWidget(button)
        columns=2 if self.width()<650 else 3 if self.width()<950 else 5
        visible=[b for b in self.buttons if not b.isHidden()]
        for i,button in enumerate(visible):self.actions.addWidget(button,i//columns,i%columns)
        self.setMinimumHeight(max(150,self.layout().minimumSize().height(),
                                  self.layout().totalHeightForWidth(max(1,self.width()))))
