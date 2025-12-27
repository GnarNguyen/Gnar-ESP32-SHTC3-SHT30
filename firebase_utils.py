import firebase_admin
from firebase_admin import credentials, db

# Biến lưu app global
_app = None

def init_firebase():
    global _app
try:
    app = firebase_admin.get_app()
except ValueError:
    cred = credentials.Certificate("serviceAccountKey.json") # Đảm bảo đúng tên file key
    app = firebase_admin.initialize_app(cred, {
        "databaseURL": "https://esp32-9c3b9-default-rtdb.asia-southeast1.firebasedatabase.app/"
    })

def get_ref(path):
    # Luôn gọi init trước để đảm bảo kết nối
    init_firebase()
    return db.reference(path)