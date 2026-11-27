from PySide6.QtGui import QColor, QFont

NAVY = '#0B1C2C'
ICE = '#D9EDFF'
GOLD = '#E8C36A'


def font(size=11, bold=False, family='Noto Sans CJK SC'):
    f = QFont(family, size)
    f.setBold(bold)
    return f


STYLE = '''
QWidget { color: #E8F4FF; font-family: "Noto Sans CJK SC", "Microsoft YaHei", sans-serif; font-size: 13px; }
QWidget#night { background: #0D2232; border: 1px solid #385361; border-radius: 16px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QLabel { background: transparent; border: none; }
QLabel#eyebrow { color: #D4B778; font-size: 11px; letter-spacing: 3px; }
QLabel#muted { color: #9AB4C7; font-size: 12px; }
QLabel#section { color: #E8C36A; font-size: 13px; font-weight: 600; }
QPushButton { background: #193748; border: 1px solid #345163; border-radius: 8px; padding: 9px 12px; text-align: center; }
QPushButton:hover { background: #254D60; border-color: #7EB6CD; }
QPushButton:pressed { background: #102C3A; }
QPushButton:checked { background: #2B5363; border-color: #E8C36A; color: #FFE7AB; }
QPushButton#primary { background: #E5C684; color: #142834; font-weight: bold; border-color: #F4DFAD; }
QPushButton#primary:hover { background: #F1D7A0; }
QPushButton#tiny { padding: 5px 10px; background: transparent; }
QComboBox { border: 1px solid #345163; background: #142D3F; border-radius: 7px; padding: 7px; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: #142D3F; selection-background-color: #345163; padding: 5px; }
QSlider::groove:horizontal { height: 4px; background: #294453; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #A6CCE6; border-radius: 2px; }
QSlider::handle:horizontal { width: 15px; margin: -6px 0; background: #F0D7A0; border: 2px solid #FAE8BF; border-radius: 8px; }
QCheckBox { spacing: 9px; padding: 5px 0; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #53758B; border-radius: 4px; background: #102737; }
QCheckBox::indicator:checked { background: #E5C684; border-color: #F3DDA9; image: none; }
QLineEdit { background: #102737; border: 1px solid #345163; border-radius: 7px; padding: 8px; }
QToolTip { background: #183547; color: #F1F7FF; border: 1px solid #5D7B89; padding: 7px; }
QMenu { background: #102737; color: #E8F4FF; border: 1px solid #345163; padding: 6px; }
QMenu::item { padding: 8px 23px; border-radius: 5px; }
QMenu::item:selected { background: #2B5363; }
QScrollBar:vertical { width: 5px; background: transparent; }
QScrollBar::handle:vertical { background: #385668; border-radius: 2px; min-height: 25px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
'''

# Resolve our tiny original chevron locally; no platform-native widget artwork.
from pathlib import Path
_chevron=(Path(__file__).resolve().parents[2]/'assets'/'chevron.svg').as_posix()
STYLE += f'QComboBox::down-arrow {{ image: url("{_chevron}"); width: 12px; height: 8px; }}'
