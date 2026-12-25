"""Single board shared by acquisition, detection and the printable A4 template."""
import cv2
from PyQt5.QtCore import Qt, QMarginsF, QRectF, QSaveFile, QIODevice
from PyQt5.QtGui import QPdfWriter, QPageSize, QPageLayout, QPainter, QFont, QPen
from ..core.boards import BoardSpec


def export_pdf(path):
    output = QSaveFile(str(path))
    if not output.open(QIODevice.WriteOnly):
        raise OSError(output.errorString())
    pdf = QPdfWriter(output)
    pdf.setResolution(2540)  # 100 units per mm
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape,
                                  QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter))
    pdf.setTitle("HandEye Studio | A4 ChArUco 7 x 5")
    p = QPainter(pdf)
    if not p.isActive():
        raise OSError("无法创建 PDF")
    try:
        p.scale(100, 100)
        p.setPen(Qt.NoPen)
        p.setBrush(Qt.black)
        spec = BoardSpec()
        board = spec.make_board()
        # Use OpenCV's actual marker coordinates and bit patterns as vector paths.
        p.save()
        p.translate(43.5, 30)
        for y in range(5):
            for x in range(7):
                if (x + y) % 2 == 0:
                    p.drawRect(QRectF(x * 30, y * 30, 30, 30))
        for index, corners in zip(board.getIds().flatten(), board.getObjPoints()):
            bits = cv2.aruco.generateImageMarker(board.getDictionary(), int(index), 7)
            x, y = corners[0][:2] * 1000
            cell = 22 / 7
            for row in range(7):
                for col in range(7):
                    if not bits[row, col]:
                        p.drawRect(QRectF(x + col * cell, y + row * cell, cell, cell))
        p.restore()
        p.setPen(QPen(Qt.black, 0.25))
        font = QFont("Noto Sans CJK SC")
        font.setPixelSize(4)
        p.setFont(font)
        p.drawText(QRectF(0, 10, 297, 8), Qt.AlignCenter,
                   "ChArUco   7 × 5     /     30 mm + 22 mm     /     DICT_5X5_1000")
        p.drawText(QRectF(0, 189, 297, 8), Qt.AlignCenter,
                   "A4 横向   ·   实际大小 100%   ·   请勿缩放   ·   图案外框 210 × 150 mm")
    finally:
        p.end()
    del pdf
    if not output.commit():
        raise OSError(output.errorString())
