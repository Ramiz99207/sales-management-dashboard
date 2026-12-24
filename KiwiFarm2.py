import sys
import os
import re
import sqlite3
import traceback
from datetime import datetime


def exception_hook(exctype, value, tb):
    print('Xəta baş verdi:')
    traceback.print_exception(exctype, value, tb)
    sys.__excepthook__(exctype, value, tb)


sys.excepthook = exception_hook

from PyQt5.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
    QLabel, QGridLayout, QDesktopWidget, QLineEdit,
    QMessageBox, QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit, QFileDialog, QInputDialog
)
from PyQt5.QtGui import QFont
from PyQt5.QtCore import Qt

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure


USERS = {
    "admin": ("admin", "admin"),
    "satisci": ("1111", "sales_role"),
    "anbarci": ("2222", "inventory_role")
}


if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
DB_PATH = os.path.join(BASE_DIR, "data.db")




def _like(pattern, value):

    if pattern is None or value is None:
        return None
    rx = re.escape(str(pattern).casefold()).replace("%", ".*")
    return re.fullmatch(rx, str(value).casefold(), re.DOTALL) is not None


class _Cursor:


    def __init__(self, cur):
        self._cur = cur

    def execute(self, sql, params=()):
        sql = sql.replace("%s", "?").replace("ILIKE", "LIKE")
        self._cur.execute(sql, params)
        return self

    def fetchall(self):
        return self._cur.fetchall()

    def fetchone(self):
        return self._cur.fetchone()

    @property
    def rowcount(self):
        return self._cur.rowcount

    def close(self):
        self._cur.close()


class _Connection:
    def __init__(self, conn):
        self._conn = conn

    def cursor(self):
        return _Cursor(self._conn.cursor())

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()


class Database:
    def __init__(self):
        raw = sqlite3.connect(DB_PATH)
        raw.create_function("LIKE", 2, _like)
        self.conn = _Connection(raw)
        self.cursor = self.conn.cursor()
        self.init_db()
        print("Lokal baza (data.db) uğurla açıldı!")

    def init_db(self):
        c = self.cursor
        c.execute("""
            CREATE TABLE IF NOT EXISTS mproducts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE, unit TEXT, price NUMERIC, quantity INTEGER, sold INTEGER DEFAULT 0
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS sales(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product TEXT, quantity INTEGER, price NUMERIC, total NUMERIC, date TEXT
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS kassa_operations(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kassa_type TEXT, op_type TEXT, amount NUMERIC, currency TEXT DEFAULT 'AZN',
                purpose TEXT, note TEXT, date TEXT
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS levazimat(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT, quantity NUMERIC, date TEXT
            )""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS borclar(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ad TEXT NOT NULL, qeyd TEXT, mebleg NUMERIC NOT NULL,
                tarix TEXT DEFAULT CURRENT_TIMESTAMP, odenilen NUMERIC DEFAULT 0
            )""")
        self.conn.commit()

    def fetchall_safe(self):
        try:
            return self.cursor.fetchall()
        except Exception:
            return []


    def get_products(self):
        self.cursor.execute("SELECT id, name, unit, price, quantity, sold FROM mproducts ORDER BY name ASC")
        return self.fetchall_safe()

    def add_product(self, name, unit, price, quantity, sold):
        try:
            self.cursor.execute(
                "INSERT INTO mproducts(name, unit, price, quantity, sold) VALUES(%s,%s,%s,%s,%s)",
                (name, unit, price, quantity, sold))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            self.conn.rollback()
            raise ValueError("Bu adlı məhsul artıq mövcuddur!")

    def update_product(self, p_id, name, unit, price, quantity, sold):
        self.cursor.execute(
            "UPDATE mproducts SET name=%s, unit=%s, price=%s, quantity=%s, sold=%s WHERE id=%s",
            (name, unit, price, quantity, sold, p_id))
        self.conn.commit()

    def delete_product(self, p_id):
        self.cursor.execute("DELETE FROM mproducts WHERE id=%s", (p_id,))
        self.conn.commit()

    def get_sales(self):
        self.cursor.execute("SELECT id, date, product, quantity, price, total FROM sales ORDER BY id DESC")
        return self.fetchall_safe()

 
    def add_kassa_op(self, kassa_type, op_type, amount, currency, purpose, note):
        tarix = datetime.now().strftime("%d-%m-%Y %H:%M")
        self.cursor.execute(
            "INSERT INTO kassa_operations(kassa_type, op_type, amount, currency, purpose, note, date) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s)",
            (kassa_type, op_type, amount, currency, purpose, note, tarix))
        self.conn.commit()

    def get_kassa_balances(self, kassa_type):
        self.cursor.execute("SELECT op_type, amount, currency FROM kassa_operations WHERE kassa_type=%s",
                            (kassa_type,))
        balances = {"AZN": 0.0, "RUB": 0.0, "USD": 0.0}
        for op_type, amount, curr in self.fetchall_safe():
            c = curr.upper() if curr else "AZN"
            balances.setdefault(c, 0.0)
            balances[c] += float(amount) if op_type == "Mədaxil" else -float(amount)
        return balances

    def get_kassa_balance(self, kassa_type):
        return self.get_kassa_balances(kassa_type).get("AZN", 0.0)

    def get_kassa_history_text(self, kassa_type, search_query=""):
        if search_query:
            self.cursor.execute("""
                SELECT op_type, amount, currency, purpose, note, date FROM kassa_operations
                WHERE kassa_type=%s AND (purpose ILIKE %s OR note ILIKE %s)
                ORDER BY id DESC""", (kassa_type, f"%{search_query}%", f"%{search_query}%"))
        else:
            self.cursor.execute(
                "SELECT op_type, amount, currency, purpose, note, date FROM kassa_operations "
                "WHERE kassa_type=%s ORDER BY id DESC", (kassa_type,))
        text = ""
        for op_type, amount, curr, purpose, note, date in self.fetchall_safe():
            text += f"[{date}] {op_type}: {amount} {curr or 'AZN'} - {purpose} ({note})\n"
        return text

    def get_kassa_ops_data(self, kassa_type, search_query=""):
        if search_query:
            q = f"%{search_query}%"
            self.cursor.execute("""
                SELECT id, date, op_type, amount, currency, purpose, note
                FROM kassa_operations
                WHERE kassa_type=%s AND (purpose ILIKE %s OR note ILIKE %s OR op_type ILIKE %s)
                ORDER BY id DESC""", (kassa_type, q, q, q))
        else:
            self.cursor.execute("""
                SELECT id, date, op_type, amount, currency, purpose, note
                FROM kassa_operations WHERE kassa_type=%s ORDER BY id DESC""", (kassa_type,))
        return self.fetchall_safe()

    def delete_kassa_op(self, op_id):
        self.cursor.execute("DELETE FROM kassa_operations WHERE id=%s", (op_id,))
        self.conn.commit()
        return True

    def add_levazimat(self, name, qty):
        tarix = datetime.now().strftime("%d-%m-%Y %H:%M")
        self.cursor.execute("INSERT INTO levazimat(name, quantity, date) VALUES(%s,%s,%s)", (name, qty, tarix))
        self.conn.commit()

    def get_levazimat(self, search_query=""):
        if search_query:
            self.cursor.execute("SELECT id, name, quantity, date FROM levazimat WHERE name ILIKE %s",
                                (f"%{search_query}%",))
        else:
            self.cursor.execute("SELECT id, name, quantity, date FROM levazimat")
        return self.fetchall_safe()

    def update_levazimat_qty(self, l_id, new_qty):
        self.cursor.execute("UPDATE levazimat SET quantity=%s WHERE id=%s", (new_qty, l_id))
        self.conn.commit()

    def add_borc(self, ad, qeyd, mebleg):
        try:
            self.cursor.execute("INSERT INTO borclar (ad, qeyd, mebleg) VALUES (%s,%s,%s)", (ad, qeyd, mebleg))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Borc əlavə edilərkən xəta: {e}")
            self.conn.rollback()
            return False

    def get_all_borclar(self):
        try:
            self.cursor.execute(
                "SELECT id, ad, qeyd, mebleg, odenilen, tarix FROM borclar ORDER BY id DESC")
            return self.cursor.fetchall()
        except Exception as e:
            print(f"Borclar oxunarkən xəta: {e}")
            self.conn.rollback()
            return []

    def delete_borc(self, borc_id):
        try:
            self.cursor.execute("DELETE FROM borclar WHERE id=%s", (borc_id,))
            deleted = self.cursor.rowcount > 0
            self.conn.commit()
            return deleted
        except Exception as e:
            print(f"Borc silinərkən xəta: {e}")
            self.conn.rollback()
            return False

    def borc_odenis_et(self, borc_id, amount):
        try:
            self.cursor.execute("SELECT mebleg, odenilen FROM borclar WHERE id=%s", (borc_id,))
            result = self.cursor.fetchone()
            if not result:
                return False, "Borc tapılmadı."
            mebleg, odenilen = float(result[0]), float(result[1] or 0)
            qaliq = mebleg - odenilen
            if amount <= 0:
                return False, "Ödəniş məbləği 0-dan böyük olmalıdır."
            if amount > qaliq + 1e-9:
                return False, f"Qalan borc yalnız {qaliq:.2f} AZN-dir."
            yeni_odenilen = odenilen + amount
            self.cursor.execute("UPDATE borclar SET odenilen=%s WHERE id=%s", (yeni_odenilen, borc_id))
            self.conn.commit()
            return True, mebleg - yeni_odenilen
        except Exception as e:
            print(f"Borc ödənişi zamanı xəta: {e}")
            self.conn.rollback()
            return False, str(e)



class KassaWidget(QWidget):
    def __init__(self, db, kassa_type, back_callback):
        super().__init__()
        self.db = db
        self.kassa_type = kassa_type
        self.back_callback = back_callback
        self.selected_op_id = None

        layout = QVBoxLayout()

        top_bar = QHBoxLayout()
        self.btn_back = QPushButton("← Geri (Menyu)")
        self.btn_back.setStyleSheet("background-color: #555; color: white; font-weight: bold; padding: 6px;")
        self.btn_back.clicked.connect(self.back_callback)
        top_bar.addWidget(self.btn_back)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        self.lbl_balans = QLabel("Balans: 0.00 AZN | 0.00 RUB | 0.00 USD")
        self.lbl_balans.setFont(QFont("Arial", 14, QFont.Bold))
        self.lbl_balans.setAlignment(Qt.AlignCenter)

        self.search_kassa = QLineEdit()
        self.search_kassa.setPlaceholderText("Tarixçədə axtar (Təyinat, Qeyd, Əməliyyat)...")
        self.search_kassa.setStyleSheet("padding: 5px; font-size: 13px;")

        input_layout = QHBoxLayout()
        self.input_mebleg = QLineEdit()
        self.input_mebleg.setPlaceholderText("Məbləğ")

        self.combo_currency = QComboBox()
        self.combo_currency.addItems(["AZN", "RUB", "USD"])

        input_layout.addWidget(self.input_mebleg)
        input_layout.addWidget(self.combo_currency)

        self.input_teyinat = QLineEdit()
        self.input_teyinat.setPlaceholderText("Təyinat")

        self.input_qeyd = QLineEdit()
        self.input_qeyd.setPlaceholderText("Qeyd")

        btn_layout = QHBoxLayout()
        self.btn_medaxil = QPushButton("Mədaxil")
        self.btn_medaxil.setStyleSheet("background-color: #2ecc71; color: white; font-weight: bold; height: 35px;")
        self.btn_mexaric = QPushButton("Məxaric")
        self.btn_mexaric.setStyleSheet("background-color: #e74c3c; color: white; font-weight: bold; height: 35px;")
        btn_layout.addWidget(self.btn_medaxil)
        btn_layout.addWidget(self.btn_mexaric)

        self.history_table = QTableWidget()
        self.history_table.setColumnCount(7)
        self.history_table.setHorizontalHeaderLabels(["ID", "Tarix", "Növ", "Məbləğ", "Valyuta", "Təyinat", "Qeyd"])
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

        self.btn_delete = QPushButton(" Seçilmiş Əməliyyatı Sil")
        self.btn_delete.setStyleSheet("background-color: #c0392b; color: white; font-weight: bold; height: 32px;")

        layout.addWidget(self.lbl_balans)
        layout.addWidget(QLabel("Yeni Əməliyyat:"))
        layout.addLayout(input_layout)
        layout.addWidget(self.input_teyinat)
        layout.addWidget(self.input_qeyd)
        layout.addLayout(btn_layout)
        layout.addSpacing(10)
        layout.addWidget(QLabel("Tarixçə Filtrləmə:"))
        layout.addWidget(self.search_kassa)
        layout.addWidget(self.history_table)
        layout.addWidget(self.btn_delete)
        self.setLayout(layout)

        self.btn_medaxil.clicked.connect(lambda: self.process_op("Mədaxil"))
        self.btn_mexaric.clicked.connect(lambda: self.process_op("Məxaric"))
        self.btn_delete.clicked.connect(self.delete_op)
        self.search_kassa.textChanged.connect(self.update_ui)
        self.history_table.cellClicked.connect(self.select_row)

        self.update_ui()

    def select_row(self, row):
        try:
            self.selected_op_id = int(self.history_table.item(row, 0).text())
        except Exception:
            self.selected_op_id = None

    def update_ui(self):
        balances = self.db.get_kassa_balances(self.kassa_type)
        self.lbl_balans.setText(
            f"Balans: {balances.get('AZN', 0):.2f} AZN | {balances.get('RUB', 0):.2f} RUB | {balances.get('USD', 0):.2f} USD"
        )
        q = self.search_kassa.text().strip()
        ops = self.db.get_kassa_ops_data(self.kassa_type, q)

        self.history_table.setRowCount(len(ops))
        for row_idx, row_data in enumerate(ops):
            op_id, dt, op_type, amount, curr, purpose, note = row_data
            vals = [op_id, dt, op_type, f"{float(amount):.2f}", curr or "AZN", purpose or "-", note or "-"]
            for col_idx, val in enumerate(vals):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignCenter)
                self.history_table.setItem(row_idx, col_idx, item)

        self.selected_op_id = None

    def process_op(self, op_type):
        try:
            mebleg = float(self.input_mebleg.text().replace(',', '.'))
        except ValueError:
            QMessageBox.warning(self, "Xəta", "Məbləği düzgün daxil edin!")
            return

        currency = self.combo_currency.currentText()

        self.db.add_kassa_op(
            self.kassa_type, op_type, mebleg, currency,
            self.input_teyinat.text().strip(), self.input_qeyd.text().strip()
        )

        self.input_mebleg.clear()
        self.input_teyinat.clear()
        self.input_qeyd.clear()
        self.update_ui()

    def delete_op(self):
        if not self.selected_op_id:
            QMessageBox.warning(self, "Xəta", "Silmək üçün tarixçə cədvəlindən bir əməliyyat seçin!")
            return

        reply = QMessageBox.question(
            self, "Təsdiq", "Seçilmiş əməliyyatı silməyə əminsiniz?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self.db.delete_kassa_op(self.selected_op_id)
            self.update_ui()
            QMessageBox.information(self, "Uğurlu", "Əməliyyat uğurla silindi!")



class LevazimatWidget(QWidget):
    def __init__(self, db, back_callback):
        super().__init__()
        self.db = db
        self.back_callback = back_callback
        self.selected_row_id = None

        layout = QVBoxLayout()
        top_bar = QHBoxLayout()
        self.btn_back = QPushButton("← Geri (Menyu)")
        self.btn_back.setStyleSheet("background-color: #555; color: white; font-weight: bold; padding: 6px;")
        self.btn_back.clicked.connect(self.back_callback)
        top_bar.addWidget(self.btn_back)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Axtar...")
        layout.addWidget(self.search_input)

        form_layout = QHBoxLayout()
        self.input_ad = QLineEdit()
        self.input_ad.setPlaceholderText("Məhsul adı")
        self.input_say = QLineEdit()
        self.input_say.setPlaceholderText("Say")
        self.btn_add = QPushButton("+ Əlavə Et")
        self.btn_add.setStyleSheet("background-color: #003399; color: white; font-weight: bold;")
        form_layout.addWidget(self.input_ad)
        form_layout.addWidget(self.input_say)
        form_layout.addWidget(self.btn_add)
        layout.addLayout(form_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["ID", "Tarix", "Məhsul Adı", "Say / Miqdar"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)

        self.btn_use = QPushButton("İstifadə Et")
        self.btn_use.setStyleSheet("background-color: #e67e22; color: white; font-weight: bold; height: 35px;")
        layout.addWidget(self.btn_use)
        self.setLayout(layout)

        self.btn_add.clicked.connect(self.add_item)
        self.btn_use.clicked.connect(self.use_item)
        self.search_input.textChanged.connect(self.load_data)
        self.table.cellClicked.connect(self.select_row)

        self.load_data()

    def load_data(self):
        q = self.search_input.text().strip()
        data = self.db.get_levazimat(q)
        self.table.setRowCount(len(data))
        for r_idx, r_data in enumerate(data):
            l_id, name, qty, date = r_data
            vals = [l_id, date, name, qty]
            for c_idx, val in enumerate(vals):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r_idx, c_idx, item)

    def select_row(self, row):
        try:
            self.selected_row_id = int(self.table.item(row, 0).text())
        except Exception:
            pass

    def add_item(self):
        ad = self.input_ad.text().strip()
        try:
            say = float(self.input_say.text().replace(',', '.'))
        except Exception:
            QMessageBox.warning(self, "Xəta", "Say düzgün daxil edilməyib!")
            return
        if not ad:
            return
        self.db.add_levazimat(ad, say)
        self.input_ad.clear()
        self.input_say.clear()
        self.load_data()

    def use_item(self):
        if not self.selected_row_id:
            QMessageBox.warning(self, "Xəta", "Siyahıdan levazimat seçin!")
            return

        self.db.cursor.execute("SELECT name, quantity FROM levazimat WHERE id=%s", (self.selected_row_id,))
        res = self.db.cursor.fetchone()
        if not res:
            return
        name, current_qty = res
        current_qty = float(current_qty)

        val, ok = QInputDialog.getDouble(self, "İstifadə Et", f"'{name}' üçün istifadə miqdarı daxil edin:", 0, 0,
                                         current_qty, 2)
        if ok:
            new_qty = current_qty - val
            self.db.update_levazimat_qty(self.selected_row_id, new_qty)
            self.load_data()
            QMessageBox.information(self, "Uğurlu", f"{val} ədəd istifadə edildi.")



class Dashboard(QWidget):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.layout = QVBoxLayout()
        self.setLayout(self.layout)
        self.figure = Figure(figsize=(10, 8))
        self.canvas = FigureCanvas(self.figure)
        self.layout.addWidget(self.canvas)

    def refresh_dashboard(self):
        data = self.db.get_products()
        self.figure.clear()
        if not data:
            self.canvas.draw()
            return
        names, quantities, solds, profits, remains = [], [], [], [], []
        for item in data:
            _, name, _, price, quantity, sold = item
            price = float(price)
            names.append(name)
            quantities.append(quantity)
            solds.append(sold)
            profits.append(sold * price)
            remains.append(quantity - sold)

        ax1 = self.figure.add_subplot(221)
        ax1.bar(names, quantities, color='royalblue')
        ax1.set_title("Ümumi Miqdar")
        ax2 = self.figure.add_subplot(222)
        ax2.bar(names, solds, color='orange')
        ax2.set_title("Satılan Məhsullar")
        ax3 = self.figure.add_subplot(223)
        if sum(profits) > 0:
            ax3.pie(profits, labels=names, autopct='%1.1f%%')
        ax3.set_title("Satış Məbləği")
        ax4 = self.figure.add_subplot(224)
        ax4.plot(names, remains, marker='o', color='green')
        ax4.set_title("Qalıq Anbar")
        self.figure.tight_layout()
        self.canvas.draw()


class ProductManager(QWidget):
    def __init__(self, db, back_callback):
        super().__init__()
        self.db = db
        self.back_callback = back_callback
        self.selected_id = None

        top_bar = QHBoxLayout()
        self.btn_back = QPushButton("← Geri (Menyu)")
        self.btn_back.setStyleSheet("background-color: #555; color: white; font-weight: bold; padding: 6px;")
        self.btn_back.clicked.connect(self.back_callback)
        top_bar.addWidget(self.btn_back)
        top_bar.addStretch()

        self.tabs = QTabWidget()
        self.main_tab = QWidget()
        self.dashboard_tab = Dashboard(self.db)
        self.tabs.addTab(self.main_tab, "Məhsullar")
        self.tabs.addTab(self.dashboard_tab, "Dashboard")

        self.main_layout = QVBoxLayout()
        self.main_layout.addLayout(top_bar)
        self.main_layout.addWidget(self.tabs)
        self.setLayout(self.main_layout)

        self.setup_main_tab()
        self.load_data()

    def setup_main_tab(self):
        self.layout = QVBoxLayout()
        form_layout = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Məhsul Adı")
        self.unit_input = QLineEdit()
        self.unit_input.setPlaceholderText("Vahid")
        self.price_input = QLineEdit()
        self.price_input.setPlaceholderText("Qiymət")
        self.quantity_input = QLineEdit()
        self.quantity_input.setPlaceholderText("Say")
        self.sold_input = QLineEdit()
        self.sold_input.setPlaceholderText("Satılan")
        self.sold_input.setText("0")

        form_layout.addWidget(self.name_input)
        form_layout.addWidget(self.unit_input)
        form_layout.addWidget(self.price_input)
        form_layout.addWidget(self.quantity_input)
        form_layout.addWidget(self.sold_input)
        self.layout.addLayout(form_layout)

        button_layout = QHBoxLayout()
        self.add_btn = QPushButton("Məhsul Əlavə Et")
        self.update_btn = QPushButton("Yenilə")
        self.delete_btn = QPushButton("Sil")
        self.refresh_btn = QPushButton("Dashboard Yenilə")
        button_layout.addWidget(self.add_btn)
        button_layout.addWidget(self.update_btn)
        button_layout.addWidget(self.delete_btn)
        button_layout.addWidget(self.refresh_btn)
        self.layout.addLayout(button_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(11)
        self.table.setHorizontalHeaderLabels(
            ["ID", "Ad", "Vahid", "Qiymət", "Anbar", "Satılan", "Qalıq", "Ümumi Dəyər", "Satış Cəmi", "Qalıq Cəmi",
             "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.layout.addWidget(self.table)
        self.main_tab.setLayout(self.layout)

        self.add_btn.clicked.connect(self.add_product)
        self.delete_btn.clicked.connect(self.delete_product)
        self.update_btn.clicked.connect(self.update_product)
        self.refresh_btn.clicked.connect(self.refresh_dashboard)
        self.table.cellClicked.connect(self.load_selected_row)

    def load_data(self):
        data = self.db.get_products()
        self.table.setRowCount(len(data))
        for row_idx, row_data in enumerate(data):
            p_id, name, unit, price, qty, sold = row_data
            price = float(price)
            rem = qty - sold
            status = "OUT" if rem <= 0 else ("LOW" if rem < 10 else "OK")
            values = [p_id, name, unit, price, qty, sold, rem, qty * price, sold * price, rem * price, status]
            for col_idx, val in enumerate(values):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row_idx, col_idx, item)

    def load_selected_row(self, row):
        try:
            self.selected_id = int(self.table.item(row, 0).text())
            self.name_input.setText(self.table.item(row, 1).text())
            self.unit_input.setText(self.table.item(row, 2).text())
            self.price_input.setText(self.table.item(row, 3).text())
            self.quantity_input.setText(self.table.item(row, 4).text())
            self.sold_input.setText(self.table.item(row, 5).text())
        except Exception:
            pass

    def add_product(self):
        try:
            if self.db.add_product(self.name_input.text().strip(), self.unit_input.text(),
                                   float(self.price_input.text().replace(',', '.')),
                                   int(self.quantity_input.text()),
                                   int(self.sold_input.text())):
                self.load_data()
                self.clear_inputs()
        except Exception as e:
            QMessageBox.warning(self, "Xəta", str(e))

    def update_product(self):
        if not self.selected_id:
            return
        try:
            self.db.update_product(self.selected_id, self.name_input.text(), self.unit_input.text(),
                                   float(self.price_input.text().replace(',', '.')),
                                   int(self.quantity_input.text()),
                                   int(self.sold_input.text()))
            self.load_data()
            self.clear_inputs()
        except Exception as e:
            QMessageBox.warning(self, "Xəta", str(e))

    def delete_product(self):
        if not self.selected_id:
            return
        self.db.delete_product(self.selected_id)
        self.load_data()
        self.clear_inputs()

    def refresh_dashboard(self):
        self.dashboard_tab.refresh_dashboard()

    def clear_inputs(self):
        self.selected_id = None
        self.name_input.clear()
        self.unit_input.clear()
        self.price_input.clear()
        self.quantity_input.clear()
        self.sold_input.setText("0")



class SaleWidget(QWidget):
    def __init__(self, db, back_callback):
        super().__init__()
        self.db = db
        self.back_callback = back_callback

        layout = QVBoxLayout()
        top_bar = QHBoxLayout()
        self.btn_back = QPushButton("← Geri (Menyu)")
        self.btn_back.setStyleSheet("background-color: #555; color: white; font-weight: bold; padding: 6px;")
        self.btn_back.clicked.connect(self.back_callback)
        top_bar.addWidget(self.btn_back)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        self.product_box = QComboBox()
        self.quantity_box = QSpinBox()
        self.quantity_box.setMinimum(1)
        self.quantity_box.setMaximum(999999)
        self.price_label = QLabel("Baza Qiyməti: 0 AZN")
        self.custom_price_box = QDoubleSpinBox()
        self.custom_price_box.setMaximum(999999)
        self.total_label = QLabel("Cəmi: 0 AZN")
        self.receipt_area = QTextEdit()
        self.receipt_area.setReadOnly(True)

        self.sell_btn = QPushButton("Satış Et")
        self.sell_btn.setStyleSheet("background-color: #003399; color: white; font-weight: bold; height: 30px;")
        self.save_btn = QPushButton("Çeki Fayla Yaz")
        self.clear_btn = QPushButton("Təmizlə")

        layout.addWidget(QLabel("Məhsul:"))
        layout.addWidget(self.product_box)
        layout.addWidget(QLabel("Miqdar:"))
        layout.addWidget(self.quantity_box)
        layout.addWidget(self.price_label)
        layout.addWidget(QLabel("Satış Qiyməti:"))
        layout.addWidget(self.custom_price_box)
        layout.addWidget(self.total_label)
        layout.addWidget(self.sell_btn)
        layout.addWidget(self.save_btn)
        layout.addWidget(self.clear_btn)
        layout.addWidget(self.receipt_area)
        self.setLayout(layout)

        self.product_box.currentIndexChanged.connect(self.update_price)
        self.quantity_box.valueChanged.connect(self.update_total)
        self.custom_price_box.valueChanged.connect(self.update_total)
        self.sell_btn.clicked.connect(self.sell_product)
        self.save_btn.clicked.connect(self.save_to_file)
        self.clear_btn.clicked.connect(self.receipt_area.clear)

        self.load_products()

    def load_products(self):
        self.product_box.clear()
        for p in self.db.get_products():
            self.product_box.addItem(p[1])
        self.update_price()

    def update_price(self):
        p_name = self.product_box.currentText()
        if not p_name:
            return
        self.db.cursor.execute("SELECT price FROM mproducts WHERE name=%s", (p_name,))
        res = self.db.cursor.fetchone()
        if res:
            price = float(res[0])
            self.price_label.setText(f"Baza Qiyməti: {price} AZN")
            self.custom_price_box.setValue(price)
            self.update_total()

    def update_total(self):
        self.total_label.setText(f"Cəmi: {(self.custom_price_box.value() * self.quantity_box.value()):.2f} AZN")

    def sell_product(self):
        p_name = self.product_box.currentText()
        if not p_name:
            return
        qty = self.quantity_box.value()
        price = self.custom_price_box.value()

        self.db.cursor.execute("SELECT price, quantity, sold FROM mproducts WHERE name=%s", (p_name,))
        res = self.db.cursor.fetchone()
        if not res:
            return
        orig_price, stock, sold = res
        orig_price = float(orig_price)

        if price < (orig_price * 0.90):
            QMessageBox.warning(self, "Xəta", "Maksimum 10% endirim edilə bilər!")
            return
        if qty > (stock - sold):
            QMessageBox.warning(self, "Xəta", "Anbarda kifayət qədər məhsul yoxdur!")
            return

        self.db.cursor.execute("UPDATE mproducts SET sold=%s WHERE name=%s", (sold + qty, p_name))
        tarix = datetime.now().strftime("%d-%m-%Y %H:%M")
        self.db.cursor.execute("INSERT INTO sales(product, quantity, price, total, date) VALUES(%s,%s,%s,%s,%s)",
                               (p_name, qty, price, qty * price, tarix))
        self.db.conn.commit()
        self.receipt_area.append(f"[{tarix}] {p_name} x{qty} - Cəmi: {qty * price:.2f} AZN")

    def save_to_file(self):
        if not self.receipt_area.toPlainText().strip():
            return
        with open(os.path.join(BASE_DIR, "ceks.txt"), "a", encoding="utf-8") as f:
            f.write(self.receipt_area.toPlainText() + "\n")



class CurrencyConverterWidget(QWidget):
    def __init__(self, back_callback):
        super().__init__()
        self.back_callback = back_callback

        self.rates = {
            "USD": 1.0,
            "EUR": 0.92,
            "AZN": 1.70,
            "TRY": 32.5,
            "GBP": 0.78,
            "RUB": 92.0
        }

        layout = QVBoxLayout()

        top_bar = QHBoxLayout()
        self.btn_back = QPushButton("← Geri (Menyu)")
        self.btn_back.setStyleSheet("background-color: #555; color: white; font-weight: bold; padding: 6px;")
        self.btn_back.clicked.connect(self.back_callback)
        top_bar.addWidget(self.btn_back)
        top_bar.addStretch()

        layout.addLayout(top_bar)

        self.amount_input = QLineEdit()
        self.amount_input.setPlaceholderText("Məbləğ (məs: 100)")

        self.from_box = QComboBox()
        self.from_box.addItems(self.rates.keys())

        self.to_box = QComboBox()
        self.to_box.addItems(self.rates.keys())

        self.btn = QPushButton("Convert et")
        self.btn.setStyleSheet("background-color: #003399; color: white; font-weight: bold; height: 35px;")
        self.btn.clicked.connect(self.convert)

        self.result_label = QLabel("Nəticə:")
        self.result_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #2c3e50; margin-top: 10px;")

        layout.addWidget(QLabel("Məbləğ:"))
        layout.addWidget(self.amount_input)
        layout.addWidget(QLabel("Buradan:"))
        layout.addWidget(self.from_box)
        layout.addWidget(QLabel("Bura:"))
        layout.addWidget(self.to_box)
        layout.addWidget(self.btn)
        layout.addWidget(self.result_label)
        layout.addStretch()

        self.setLayout(layout)

    def convert(self):
        try:
            amount = float(self.amount_input.text().replace(',', '.'))

            from_currency = self.from_box.currentText()
            to_currency = self.to_box.currentText()

            usd_value = amount / self.rates[from_currency]
            result = usd_value * self.rates[to_currency]

            now = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
            output = f"[{now}] {amount} {from_currency} → {result:.2f} {to_currency}"

            self.result_label.setText(output)

            with open(os.path.join(BASE_DIR, "currency_history.txt"), "a", encoding="utf-8") as f:
                f.write(output + "\n")

        except ValueError:
            QMessageBox.critical(self, "Xəta", "Düzgün rəqəm daxil edin!")



class BorcSiyahisiWidget(QWidget):
    def __init__(self, db, return_to_menu_callback):
        super().__init__()
        self.db = db
        self.return_to_menu_callback = return_to_menu_callback
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)

        top_bar = QHBoxLayout()
        btn_back = QPushButton("← Menyulara Qayıt")
        btn_back.setStyleSheet("background-color: #555555; color: white; font-weight: bold; padding: 6px 12px;")
        btn_back.clicked.connect(self.return_to_menu_callback)

        title = QLabel("Borc Siyahısı")
        title.setFont(QFont("Arial", 18, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)

        top_bar.addWidget(btn_back)
        top_bar.addStretch()
        top_bar.addWidget(title)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        form_layout = QHBoxLayout()

        self.txt_ad = QLineEdit()
        self.txt_ad.setPlaceholderText("Adamın adı və soyadı")

        self.txt_qeyd = QLineEdit()
        self.txt_qeyd.setPlaceholderText("Qeyd (məs: kivi çəlləyi üçün)")

        self.txt_mebleg = QLineEdit()
        self.txt_mebleg.setPlaceholderText("Borc məbləği (AZN)")

        btn_add = QPushButton("Borc Əlavə Et")
        btn_add.setStyleSheet("background-color: #2E7D32; color: white; font-weight: bold; padding: 6px 14px;")
        btn_add.clicked.connect(self.add_borc)

        form_layout.addWidget(self.txt_ad)
        form_layout.addWidget(self.txt_qeyd)
        form_layout.addWidget(self.txt_mebleg)
        form_layout.addWidget(btn_add)

        layout.addLayout(form_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([
            "ID", "Ad / Soyad", "Qeyd", "İlkin Borc", "Ödənilib", "Qalıq Borc", "Status"
        ])

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)

        self.table.keyPressEvent = self.table_key_press_event
        layout.addWidget(self.table)

        btn_payment = QPushButton(" Borc Ödənişi Et")
        btn_payment.setStyleSheet(
            "background-color: #2E7D32; color: white; font-size: 14px; font-weight: bold; padding: 8px;"
        )
        btn_payment.clicked.connect(self.payment_borc)
        layout.addWidget(btn_payment)

        btn_delete = QPushButton("Borcu Tam Sil")
        btn_delete.setStyleSheet(
            "background-color: #C62828; color: white; font-size: 14px; font-weight: bold; padding: 8px;"
        )
        btn_delete.clicked.connect(self.delete_borc)
        layout.addWidget(btn_delete)

        self.load_borclar()

    def table_key_press_event(self, event):
        """Klaviaturada Delete düyməsi sıxıldıqda borcu silir."""
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_borc()
        else:
            QTableWidget.keyPressEvent(self.table, event)

    def load_borclar(self):
        self.table.setRowCount(0)

        borclar = self.db.get_all_borclar()

        for row_idx, row_data in enumerate(borclar):
            self.table.insertRow(row_idx)

            borc_id = row_data[0]
            ad = row_data[1]
            qeyd = row_data[2] or ""
            ilkin_borc = float(row_data[3])
            odenilen = float(row_data[4] or 0)

            qaliq = ilkin_borc - odenilen

            if qaliq <= 0:
                status = "Ödənildi"
            elif odenilen > 0:
                status = "Qismən ödənilib"
            else:
                status = "Ödənilməyib"

            values = [
                borc_id, ad, qeyd,
                f"{ilkin_borc:.2f} AZN",
                f"{odenilen:.2f} AZN",
                f"{max(qaliq, 0):.2f} AZN",
                status
            ]

            for col_idx, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row_idx, col_idx, item)

    def add_borc(self):
        ad = self.txt_ad.text().strip()
        qeyd = self.txt_qeyd.text().strip()
        mebleg_text = self.txt_mebleg.text().strip()

        if not ad or not mebleg_text:
            QMessageBox.warning(self, "Xəbərdarlıq", "Zəhmət olmasa Ad və Məbləğ xanalarını doldurun!")
            return

        try:
            mebleg = float(mebleg_text.replace(',', '.'))
        except ValueError:
            QMessageBox.warning(self, "Xəbərdarlıq", "Məbləğ yalnız rəqəm olmalıdır!")
            return

        if self.db.add_borc(ad, qeyd, mebleg):
            QMessageBox.information(self, "Uğurlu", "Borc siyahıya əlavə olundu!")
            self.txt_ad.clear()
            self.txt_qeyd.clear()
            self.txt_mebleg.clear()
            self.load_borclar()
        else:
            QMessageBox.critical(self, "Xəta", "Borc əlavə edilərkən xəta baş verdi!")

    def payment_borc(self):
        selected_row = self.table.currentRow()

        if selected_row < 0:
            QMessageBox.warning(self, "Xəbərdarlıq", "Lütfən ödəniş etmək istədiyiniz borcu seçin!")
            return

        borc_id = int(self.table.item(selected_row, 0).text())
        ad = self.table.item(selected_row, 1).text()

        ilkin_borc = float(self.table.item(selected_row, 3).text().replace("AZN", "").strip())
        odenilen = float(self.table.item(selected_row, 4).text().replace("AZN", "").strip())

        qaliq = ilkin_borc - odenilen

        if qaliq <= 0:
            QMessageBox.information(self, "Məlumat", f"{ad} artıq borcunu tam qaytarıb.")
            return

        amount, ok = QInputDialog.getDouble(
            self,
            "Borc Ödənişi",
            f"{ad} üçün ödənilən məbləği daxil edin:\nQalan borc: {qaliq:.2f} AZN",
            0.00, 0.01, qaliq, 2
        )

        if not ok:
            return

        success, result = self.db.borc_odenis_et(borc_id, amount)

        if not success:
            QMessageBox.warning(self, "Xəta", str(result))
            return

        yeni_qaliq = float(result)

        if yeni_qaliq <= 0.005:
            QMessageBox.information(
                self, "Borc Qaytarıldı",
                f"{ad} borcunu tam qaytardı!\n\nÖdənilən: {amount:.2f} AZN\nQalıq: 0.00 AZN"
            )
        else:
            QMessageBox.information(
                self, "Ödəniş Qəbul edildi",
                f"{ad} tərəfindən {amount:.2f} AZN ödəndi.\n\nQalan borc: {yeni_qaliq:.2f} AZN"
            )

        self.load_borclar()

    def delete_borc(self):
        selected_row = self.table.currentRow()

        if selected_row < 0:
            QMessageBox.warning(self, "Xəbərdarlıq", "Lütfən silmək istədiyiniz borcu seçin!")
            return

        try:
            borc_id = int(self.table.item(selected_row, 0).text())
            ad = self.table.item(selected_row, 1).text()
            qeyd = self.table.item(selected_row, 2).text()
            ilkin_borc = self.table.item(selected_row, 3).text()
            odenilen = self.table.item(selected_row, 4).text()
            qaliq = self.table.item(selected_row, 5).text()
        except Exception:
            QMessageBox.warning(self, "Xəta", "Seçilmiş borcun məlumatlarını oxumaq mümkün olmadı.")
            return

        reply = QMessageBox.question(
            self, "Borcu sil",
            f"Bu borcu tamamilə silmək istəyirsiniz?\n\n"
            f"Ad: {ad}\n"
            f"Qeyd: {qeyd}\n"
            f"İlkin borc: {ilkin_borc}\n"
            f"Ödənilib: {odenilen}\n"
            f"Qalıq: {qaliq}\n\n"
            f"Bu əməliyyat geri qaytarıla bilməz!",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )

        if reply != QMessageBox.Yes:
            return

        if self.db.delete_borc(borc_id):
            QMessageBox.information(self, "Uğurlu", f"{ad} adlı şəxsin borcu silindi.")
            self.load_borclar()
        else:
            QMessageBox.critical(self, "Xəta", "Borc silinərkən bazada xəta baş verdi.")



class FinancialFlowWidget(QWidget):
    def __init__(self, db, back_callback):
        super().__init__()
        self.db = db
        self.back_callback = back_callback

        layout = QVBoxLayout()
        top_bar = QHBoxLayout()
        self.btn_back = QPushButton("← Geri (Menyu)")
        self.btn_back.setStyleSheet("background-color: #555; color: white; font-weight: bold; padding: 6px;")
        self.btn_back.clicked.connect(self.back_callback)
        top_bar.addWidget(self.btn_back)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        title = QLabel("Maliyyə Axını və Ümumi Balans")
        title.setFont(QFont("Arial", 16, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        self.info_area = QTextEdit()
        self.info_area.setReadOnly(True)
        self.info_area.setFont(QFont("Courier New", 12))
        layout.addWidget(self.info_area)

        self.setLayout(layout)
        self.refresh_data()

    def refresh_data(self):
        std_balans = self.db.get_kassa_balance("standart")
        tir_balans = self.db.get_kassa_balance("tir")

        self.db.cursor.execute("SELECT SUM(total) FROM sales")
        res = self.db.cursor.fetchone()
        sales_total = float(res[0]) if res and res[0] else 0.0

        net_balans = std_balans + tir_balans + sales_total

        report_text = "===========================================\n"
        report_text += "         MALİYYƏ AXINI HESABATI            \n"
        report_text += "===========================================\n\n"
        report_text += f" Standart Kassa Balansı : {std_balans:.2f} AZN\n"
        report_text += f" TIR Kassa Balansı      : {tir_balans:.2f} AZN\n"
        report_text += f" Satışlardan Gələn Pul  : {sales_total:.2f} AZN\n"
        report_text += "-------------------------------------------\n"
        report_text += f" ÜMUMİ NET SİSTEM DEYƏRİ: {net_balans:.2f} AZN\n\n"
        report_text += f" Yenilənmə vaxtı: {datetime.now().strftime('%d-%m-%Y %H:%M')}\n"
        report_text += "==========================================="
        self.info_area.setText(report_text)



class ReportWidget(QWidget):
    def __init__(self, db, back_callback):
        super().__init__()
        self.db = db
        self.back_callback = back_callback

        layout = QVBoxLayout()

        top_bar = QHBoxLayout()
        self.btn_back = QPushButton("← Geri (Menyu)")
        self.btn_back.setStyleSheet("background-color: #555; color: white; font-weight: bold; padding: 6px;")
        self.btn_back.clicked.connect(self.back_callback)
        self.btn_refresh = QPushButton("Yenilə")
        self.btn_refresh.setStyleSheet("background-color: #2980b9; color: white; font-weight: bold; padding: 6px 15px;")
        self.btn_refresh.clicked.connect(self.load_data)
        top_bar.addWidget(self.btn_back)
        top_bar.addStretch()
        top_bar.addWidget(self.btn_refresh)
        layout.addLayout(top_bar)

        title = QLabel("Satış Hesabatı")
        title.setFont(QFont("Arial", 16, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setFont(QFont("Arial", 12, QFont.Bold))
        self.lbl_summary.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.lbl_summary)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["ID", "Tarix", "Məhsul", "Miqdar", "Qiymət", "Cəmi"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)

        self.setLayout(layout)
        self.load_data()

    def load_data(self):
        sales = self.db.get_sales()
        self.table.setRowCount(len(sales))
        total_sum = 0.0
        total_qty = 0
        for r, (s_id, date, product, qty, price, total) in enumerate(sales):
            total_sum += float(total or 0)
            total_qty += int(qty or 0)
            vals = [s_id, date, product, qty, f"{float(price):.2f}", f"{float(total):.2f}"]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r, c, item)
        self.lbl_summary.setText(
            f"Satış sayı: {len(sales)}  |  Satılan miqdar: {total_qty}  |  Ümumi gəlir: {total_sum:.2f} AZN"
        )



class XerclerWidget(QWidget):
    def __init__(self, db, back_callback):
        super().__init__()
        self.db = db
        self.back_callback = back_callback

        layout = QVBoxLayout()

        top_bar = QHBoxLayout()
        self.btn_back = QPushButton("← Geri (Menyu)")
        self.btn_back.setStyleSheet("background-color: #555; color: white; font-weight: bold; padding: 8px;")
        self.btn_back.clicked.connect(self.back_callback)

        self.lbl_title = QLabel("XƏRCLƏR VƏ GÜNDƏLİK HESABATLAR")
        self.lbl_title.setFont(QFont("Arial", 14, QFont.Bold))

        self.btn_refresh = QPushButton("Yenilə")
        self.btn_refresh.setStyleSheet("background-color: #2980b9; color: white; font-weight: bold; padding: 8px 15px;")
        self.btn_refresh.clicked.connect(self.load_data)

        top_bar.addWidget(self.btn_back)
        top_bar.addWidget(self.lbl_title)
        top_bar.addStretch()
        top_bar.addWidget(self.btn_refresh)
        layout.addLayout(top_bar)

        stats_layout = QHBoxLayout()

        self.card_today = QLabel("Bugünkü Xərc\n0 AZN | 0 RUB | 0 USD")
        self.card_today.setStyleSheet(
            "background-color: #e74c3c; color: white; font-size: 13px; font-weight: bold; padding: 12px; border-radius: 6px;")
        self.card_today.setAlignment(Qt.AlignCenter)

        self.card_month = QLabel("Bu Aykı Xərc\n0 AZN | 0 RUB | 0 USD")
        self.card_month.setStyleSheet(
            "background-color: #d35400; color: white; font-size: 13px; font-weight: bold; padding: 12px; border-radius: 6px;")
        self.card_month.setAlignment(Qt.AlignCenter)

        self.card_total = QLabel("Ümumi Yekun Xərc\n0 AZN | 0 RUB | 0 USD")
        self.card_total.setStyleSheet(
            "background-color: #7f8c8d; color: white; font-size: 13px; font-weight: bold; padding: 12px; border-radius: 6px;")
        self.card_total.setAlignment(Qt.AlignCenter)

        stats_layout.addWidget(self.card_today)
        stats_layout.addWidget(self.card_month)
        stats_layout.addWidget(self.card_total)
        layout.addLayout(stats_layout)

        self.tabs = QTabWidget()

        self.tab_daily = QWidget()
        daily_layout = QVBoxLayout()
        self.table_daily = QTableWidget()
        self.table_daily.setColumnCount(4)
        self.table_daily.setHorizontalHeaderLabels(["Tarix", "Əsas Kassa Xərci", "TIR Kassa Xərci", "Cəmi Günlük Xərc"])
        self.table_daily.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        daily_layout.addWidget(self.table_daily)
        self.tab_daily.setLayout(daily_layout)

        self.tab_details = QWidget()
        details_layout = QVBoxLayout()

        filter_layout = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Axtar (Təyinat, Qeyd, Kassa, Valyuta və ya Tarix)...")
        self.search_input.setStyleSheet("padding: 6px; font-size: 13px;")
        self.search_input.textChanged.connect(self.filter_details)
        filter_layout.addWidget(QLabel("Axtarış:"))
        filter_layout.addWidget(self.search_input)
        details_layout.addLayout(filter_layout)

        self.table_details = QTableWidget()
        self.table_details.setColumnCount(7)
        self.table_details.setHorizontalHeaderLabels(
            ["ID", "Tarix / Saat", "Kassa Növü", "Məbləğ", "Valyuta", "Təyinat (Nəyə)", "Qeyd"])
        self.table_details.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        details_layout.addWidget(self.table_details)
        self.tab_details.setLayout(details_layout)

        self.tabs.addTab(self.tab_daily, " Günlük Yekun Xərclər")
        self.tabs.addTab(self.tab_details, " Ətraflı Məxaric Siyahısı")
        layout.addWidget(self.tabs)

        self.setLayout(layout)
        self.load_data()

    def load_data(self):
        self.db.cursor.execute("""
            SELECT id, kassa_type, amount, currency, purpose, note, date
            FROM kassa_operations
            WHERE op_type = 'Məxaric'
            ORDER BY id DESC
        """)
        all_expenses = self.db.fetchall_safe()

        today_str = datetime.now().strftime("%d-%m-%Y")
        month_str = datetime.now().strftime("%m-%Y")

        today_totals = {"AZN": 0.0, "RUB": 0.0, "USD": 0.0}
        month_totals = {"AZN": 0.0, "RUB": 0.0, "USD": 0.0}
        overall_totals = {"AZN": 0.0, "RUB": 0.0, "USD": 0.0}

        daily_grouped = {}

        for exp in all_expenses:
            e_id, k_type, amt, curr, purpose, note, dt_str = exp
            amt = float(amt) if amt else 0.0
            curr = curr.upper() if curr else "AZN"

            if curr not in overall_totals:
                overall_totals[curr] = 0.0
            overall_totals[curr] += amt

            date_part = dt_str.split(" ")[0] if (dt_str and " " in dt_str) else (dt_str or "Tarixsiz")

            if date_part == today_str:
                if curr not in today_totals:
                    today_totals[curr] = 0.0
                today_totals[curr] += amt

            if dt_str and month_str in dt_str:
                if curr not in month_totals:
                    month_totals[curr] = 0.0
                month_totals[curr] += amt

            if date_part not in daily_grouped:
                daily_grouped[date_part] = {
                    "Əsas Kassa": {"AZN": 0.0, "RUB": 0.0, "USD": 0.0},
                    "TIR Kassası": {"AZN": 0.0, "RUB": 0.0, "USD": 0.0},
                    "Total": {"AZN": 0.0, "RUB": 0.0, "USD": 0.0}
                }

            k_type_str = str(k_type).lower() if k_type else ""
            target_kassa = "Əsas Kassa" if k_type_str in ["standart", "əsas kassa", "esas kassa"] else "TIR Kassası"

            if curr not in daily_grouped[date_part][target_kassa]:
                daily_grouped[date_part][target_kassa][curr] = 0.0
            daily_grouped[date_part][target_kassa][curr] += amt

            if curr not in daily_grouped[date_part]["Total"]:
                daily_grouped[date_part]["Total"][curr] = 0.0
            daily_grouped[date_part]["Total"][curr] += amt

        self.card_today.setText(
            f"Bugünkü Xərc\n{today_totals.get('AZN', 0):.2f} AZN | {today_totals.get('RUB', 0):.2f} RUB | {today_totals.get('USD', 0):.2f} USD"
        )
        self.card_month.setText(
            f"Bu Aykı Xərc\n{month_totals.get('AZN', 0):.2f} AZN | {month_totals.get('RUB', 0):.2f} RUB | {month_totals.get('USD', 0):.2f} USD"
        )
        self.card_total.setText(
            f"Ümumi Yekun Xərc\n{overall_totals.get('AZN', 0):.2f} AZN | {overall_totals.get('RUB', 0):.2f} RUB | {overall_totals.get('USD', 0):.2f} USD"
        )

        self.table_daily.setRowCount(len(daily_grouped))
        for row_idx, (d_str, vals) in enumerate(daily_grouped.items()):
            fmt_dict = lambda d: f"{d.get('AZN', 0):.2f} AZN | {d.get('RUB', 0):.2f} RUB | {d.get('USD', 0):.2f} USD"
            items = [
                d_str,
                fmt_dict(vals['Əsas Kassa']),
                fmt_dict(vals['TIR Kassası']),
                fmt_dict(vals['Total'])
            ]
            for col_idx, val in enumerate(items):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignCenter)
                if col_idx == 3:
                    item.setFont(QFont("Arial", 9, QFont.Bold))
                self.table_daily.setItem(row_idx, col_idx, item)

        self.all_expenses_cache = all_expenses
        self.filter_details()

    def filter_details(self):
        q = self.search_input.text().strip().lower()
        filtered = []
        for exp in getattr(self, 'all_expenses_cache', []):
            e_id, k_type, amt, curr, purpose, note, dt_str = exp
            text_repr = f"{e_id} {k_type} {amt} {curr} {purpose} {note} {dt_str}".lower()
            if not q or q in text_repr:
                filtered.append(exp)

        self.table_details.setRowCount(len(filtered))
        for row_idx, row_data in enumerate(filtered):
            e_id, k_type, amt, curr, purpose, note, dt_str = row_data

            k_display = "Əsas Kassa" if str(k_type).lower() == "standart" else (
                "TIR Kassası" if str(k_type).lower() == "tir" else k_type)

            vals = [e_id, dt_str, k_display, f"{float(amt):.2f}", curr or "AZN", purpose or "-", note or "-"]
            for col_idx, val in enumerate(vals):
                item = QTableWidgetItem(str(val))
                item.setTextAlignment(Qt.AlignCenter)
                self.table_details.setItem(row_idx, col_idx, item)



class LoginWindow(QWidget):
    def __init__(self, login_success_callback):
        super().__init__()
        self.login_success_callback = login_success_callback

        layout = QVBoxLayout()
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)

        title = QLabel("DAXİL OL")
        title.setFont(QFont("Arial", 16, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)

        self.username = QLineEdit()
        self.username.setPlaceholderText("İstifadəçi adı")
        self.username.setMinimumHeight(35)

        self.password = QLineEdit()
        self.password.setPlaceholderText("Şifrə")
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setMinimumHeight(35)

        self.btn_login = QPushButton("GİRİŞ")
        self.btn_login.setMinimumHeight(38)
        self.btn_login.setStyleSheet("background-color: #003399; color: white; font-weight: bold; border-radius: 5px;")

        layout.addWidget(title)
        layout.addWidget(self.username)
        layout.addWidget(self.password)
        layout.addWidget(self.btn_login)
        self.setLayout(layout)

        self.btn_login.clicked.connect(self.handle_login)
        self.password.returnPressed.connect(self.handle_login)

    def handle_login(self):
        u = self.username.text().strip().lower()
        p = self.password.text().strip()

        if u in USERS and USERS[u][0] == p:
            self.login_success_callback(USERS[u][1])
        else:
            QMessageBox.critical(self, "Xəta", "İstifadəçi adı və ya şifrə yanlışdır!")



class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.db = Database()
        self.current_role = None

        self.setWindowTitle("Dashboard")
        self.main_layout = QVBoxLayout()
        self.setLayout(self.main_layout)

        self.show_login_screen()

    def center(self):
        qr = self.frameGeometry()
        cp = QDesktopWidget().availableGeometry().center()
        qr.moveCenter(cp)
        self.move(qr.topLeft())

    def show_login_screen(self):
        self.clear_layout()
        self.resize(320, 230)
        self.setMinimumSize(300, 200)
        self.login_widget = LoginWindow(self.on_login_success)
        self.main_layout.addWidget(self.login_widget)
        self.center()

    def on_login_success(self, role):
        self.current_role = role
        self.clear_layout()
        self.resize(850, 580)
        self.setMinimumSize(700, 500)
        self.init_menu_ui()
        self.apply_permissions()
        self.center()

    def init_menu_ui(self):
        self.menu_widget = QWidget()
        layout = QVBoxLayout(self.menu_widget)

        top_bar = QHBoxLayout()
        self.btn_logout = QPushButton("Sistemdən Çıx x")
        self.btn_logout.setStyleSheet("background-color: #cc0000; color: white; font-weight: bold; padding: 4px 10px;")
        self.btn_logout.clicked.connect(self.show_login_screen)
        top_bar.addStretch()
        top_bar.addWidget(self.btn_logout)
        layout.addLayout(top_bar)

        title = QLabel("Sales Management Dashboard")
        title.setAlignment(Qt.AlignCenter)
        title.setFont(QFont("Arial", 22, QFont.Bold))
        layout.addWidget(title)
        layout.addSpacing(20)

        grid = QGridLayout()
        grid.setSpacing(15)

        self.sales_btn = self.create_button("Sales")
        self.btn_currency = self.create_button("Valyuta Konvertoru")
        self.inventory_btn = self.create_button("Inventory")
        self.kassa_btn = self.create_button("Kassa")
        self.kassatir_btn = self.create_button("TIR Kassa")
        self.levazimat_btn = self.create_button("Levazimat")
        self.finance_btn = self.create_button("Financial Flow")
        self.reports_btn = self.create_button("Reports")
        self.borc_btn = self.create_button("Borc Siyahısı")

        grid.addWidget(self.sales_btn, 0, 0)
        grid.addWidget(self.inventory_btn, 0, 1)
        grid.addWidget(self.kassa_btn, 0, 2)
        grid.addWidget(self.kassatir_btn, 1, 0)
        grid.addWidget(self.levazimat_btn, 1, 1)
        grid.addWidget(self.finance_btn, 1, 2)
        grid.addWidget(self.reports_btn, 2, 0)
        grid.addWidget(self.btn_currency, 2, 1)
        grid.addWidget(self.borc_btn, 2, 2)

        layout.addLayout(grid)

        self.btn_xercler = QPushButton("Xərclər")
        layout.addWidget(self.btn_xercler)

        self.main_layout.addWidget(self.menu_widget)

        self.sales_btn.clicked.connect(lambda: self.open_module(SaleWidget(self.db, self.return_to_menu), 550, 700))
        self.inventory_btn.clicked.connect(
            lambda: self.open_module(ProductManager(self.db, self.return_to_menu), 1200, 800))
        self.kassa_btn.clicked.connect(
            lambda: self.open_module(KassaWidget(self.db, "standart", self.return_to_menu), 600, 650))
        self.kassatir_btn.clicked.connect(
            lambda: self.open_module(KassaWidget(self.db, "tir", self.return_to_menu), 600, 650))
        self.levazimat_btn.clicked.connect(
            lambda: self.open_module(LevazimatWidget(self.db, self.return_to_menu), 750, 650))
        self.finance_btn.clicked.connect(
            lambda: self.open_module(FinancialFlowWidget(self.db, self.return_to_menu), 500, 400))
        self.reports_btn.clicked.connect(lambda: self.open_module(ReportWidget(self.db, self.return_to_menu), 850, 600))
        self.btn_currency.clicked.connect(
            lambda: self.open_module(CurrencyConverterWidget(self.return_to_menu), 500, 400))
        self.borc_btn.clicked.connect(
            lambda: self.open_module(BorcSiyahisiWidget(self.db, self.return_to_menu), 800, 600))
        self.btn_xercler.clicked.connect(
            lambda: self.open_module(XerclerWidget(self.db, self.return_to_menu), 900, 650))

    def create_button(self, text):
        button = QPushButton(text)
        button.setMinimumHeight(120)
        button.setFont(QFont("Arial", 14, QFont.Bold))
        button.setStyleSheet("""
            QPushButton { background-color: #003399; color: white; border-radius: 12px; }
            QPushButton:hover { background-color: #3333FF; }
            QPushButton:disabled { background-color: #aaaaaa; color: #666666; border-radius: 12px; }
        """)
        return button

    def apply_permissions(self):
        if self.current_role == "sales_role":
            self.inventory_btn.setDisabled(True)
            self.levazimat_btn.setDisabled(True)
            self.finance_btn.setDisabled(True)
            self.reports_btn.setDisabled(True)
        elif self.current_role == "inventory_role":
            self.sales_btn.setDisabled(True)
            self.kassa_btn.setDisabled(True)
            self.kassatir_btn.setDisabled(True)
            self.finance_btn.setDisabled(True)
            self.reports_btn.setDisabled(True)

    def open_module(self, widget, width, height):
        self.clear_layout()
        self.resize(width, height)
        self.setMinimumSize(450, 350)
        self.main_layout.addWidget(widget)
        self.center()

    def return_to_menu(self):
        self.clear_layout()
        self.resize(850, 580)
        self.setMinimumSize(700, 500)
        self.init_menu_ui()
        self.apply_permissions()
        self.center()

    def clear_layout(self):
        while self.main_layout.count():
            child = self.main_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())