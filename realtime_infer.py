import time
import joblib
import pandas as pd
import datetime
import json
import smtplib
import requests
from collections import deque
from email.mime.text import MIMEText
from plyer import notification
from firebase_utils import get_ref

# CẤU HÌNH 
MODEL_PATH = "ai_model.pkl"
COLS_PATH = "model_columns.pkl"
SETTINGS_FILE = "settings.json"

INTERVAL = 2          
FROZEN_TIMEOUT = 45   
LIMIT_T_HIGH = 34.5; LIMIT_RH_HIGH = 59.0

# Bộ nhớ đệm riêng cho từng Node
node_buffers = {} 
last_processed_time = {} 

# Quản lý thời gian gửi thông báo
last_alert_time = 0
ALERT_COOLDOWN = 60 # 60 giây mới được spam 1 lần

NODE_NAMES = {"node_1": "Kho 1", "node_2": "Kho 2"}

def load_settings():
    try:
        with open(SETTINGS_FILE, "r") as f: return json.load(f)
    except: return {}

# CÁC HÀM GỬI CẢNH BÁO
def send_desktop_notify(title, msg):
    try: notification.notify(title=title, message=msg, timeout=5)
    except: pass

def send_telegram(msg, token, chat_id):
    if not token or not chat_id: return
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        requests.post(url, json={"chat_id": chat_id, "text": msg})
        print(f"   -> Đã gửi Telegram tới: {chat_id}")
    except Exception as e: print(f"Lỗi Telegram: {e}")

def send_email(subject, body, settings):
    sender = settings.get("email_sender")
    password = settings.get("email_password")
    recipients = settings.get("email_recipients", [])
    if isinstance(recipients, str): recipients = [recipients]  
    # Nối các email lại bằng dấu phẩy để gửi 1 lần cho nhiều người
    receiver_str = ", ".join(recipients) 
    if not sender or not password or not receiver_str: 
        print("   ⚠️ Lỗi gửi mail: Thiếu thông tin gửi/nhận (Check settings.json)")
        return
    try:
        msg = MIMEText(body)
        msg['Subject'] = subject
        msg['From'] = sender
        msg['To'] = receiver_str
        
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
            server.login(sender, password)
            server.send_message(msg)
        print(f"   -> Đã gửi Email tới: {receiver_str}")
    except Exception as e: print(f" Lỗi Email: {e}")
# LOGIC AI
def get_features_from_buffer(buffer):
    df = pd.DataFrame(list(buffer))
    latest = df.iloc[-1].copy()
    row = {'T': latest['T'], 'RH': latest['RH']}
    
    for w in [3, 6]:
        if len(df) >= w:
            row[f'T_mean_{w}'] = df['T'].tail(w).mean()
            row[f'T_std_{w}'] = df['T'].tail(w).std()
            row[f'T_diff_{w}'] = df['T'].diff(w).iloc[-1]
            row[f'RH_mean_{w}'] = df['RH'].tail(w).mean()
            row[f'RH_std_{w}'] = df['RH'].tail(w).std()
            row[f'RH_diff_{w}'] = df['RH'].diff(w).iloc[-1]
        else:
            row[f'T_mean_{w}'] = row['T']; row[f'T_std_{w}'] = 0; row[f'T_diff_{w}'] = 0
            row[f'RH_mean_{w}'] = row['RH']; row[f'RH_std_{w}'] = 0; row[f'RH_diff_{w}'] = 0

    now = datetime.datetime.now()
    row['hour'] = now.hour; row['minute'] = now.minute
    return pd.DataFrame([row])

def run_realtime_inference():
    print("🧠 AI ENGINE STARTED (FULL FEATURES)...")
    global last_alert_time
    
    try:
        model = joblib.load(MODEL_PATH)
        model_cols = joblib.load(COLS_PATH)
        print("✅ Đã load Model AI.")
    except:
        model = None
        print("⚠️ Chạy chế độ so sánh ngưỡng.")

    while True:
        try:
            all_states = get_ref("/state").get()
            if not all_states:
                time.sleep(INTERVAL); continue

            dangerous_nodes = [] 
            warning_nodes = []   
            alert_details = []

            for node_id, data in all_states.items():
                if not isinstance(data, dict): continue
                node_name = NODE_NAMES.get(node_id, node_id)
                
                curr_t = float(data.get('T', 0))
                curr_rh = float(data.get('RH', 0))
                updated_at_str = data.get('updated_at', "")
                
                # Check Offline
                is_offline = False
                try:
                    last_ts = datetime.datetime.strptime(updated_at_str, "%Y-%m-%dT%H:%M:%S")
                    if (datetime.datetime.now() - last_ts).total_seconds() > FROZEN_TIMEOUT:
                        is_offline = True
                except: is_offline = True

                if is_offline:
                    get_ref(f"/ai/{node_id}").update({"risk_level": "OFFLINE", "risk_prob": 0})
                    continue

                # Buffer
                if node_id not in node_buffers: node_buffers[node_id] = deque(maxlen=10)
                if updated_at_str != last_processed_time.get(node_id, ""):
                    node_buffers[node_id].append({'T': curr_t, 'RH': curr_rh})
                    last_processed_time[node_id] = updated_at_str
                # AI Logic
                risk_prob = 0.0; risk_level = "GREEN"
                # So sánh ngưỡng cứng
                if curr_t > LIMIT_T_HIGH or curr_rh > LIMIT_RH_HIGH: 
                    risk_prob = 1.0; risk_level = "RED"
                # Nếu ngưỡng ok thì mới hỏi AI
                elif model and len(node_buffers[node_id]) >= 3:
                    try:
                        inp = get_features_from_buffer(node_buffers[node_id])
                        for c in model_cols: 
                            if c not in inp.columns: inp[c] = 0
                        risk_prob = model.predict_proba(inp[model_cols])[0][1]
                    except: pass
                if risk_prob >= 0.7: risk_level = "RED"
                elif risk_prob >= 0.4: risk_level = "YELLOW"               
                # In ra màn hình 
                print(f"   🔍 {node_name}: T={curr_t}°C | RH={curr_rh}% | Risk={int(risk_prob*100)}% ({risk_level})")
                get_ref(f"/ai/{node_id}").update({
                    "risk_prob": float(risk_prob),
                    "risk_level": risk_level,
                    "updated_at": datetime.datetime.now().isoformat()
                })                
                if risk_level == "RED": 
                    dangerous_nodes.append(node_name)
                    # Thêm thông tin chi tiết vào tin nhắn cảnh báo
                    alert_details.append(f"{node_name}: T={curr_t}°C, RH={curr_rh}% (Risk {int(risk_prob*100)}%)")
                elif risk_level == "YELLOW": 
                    warning_nodes.append(node_name)

            # XỬ LÝ GỬI MAIL
            current_cmd = "CLEAR_ALARM"
            if dangerous_nodes:
                current_cmd = "SMART_ALARM"
                current_ts = time.time()
                
                if current_ts - last_alert_time > ALERT_COOLDOWN:
                    last_alert_time = current_ts
                    msg = " | ".join(alert_details)
                    settings = load_settings()
                    
                    print("🔥 PHÁT HIỆN NGUY HIỂM -> ĐANG GỬI CẢNH BÁO...")
                    if settings.get("enable_telegram", False):
                                            token = settings.get("telegram_token")
                                            # Lấy danh sách ID
                                            chat_ids = settings.get("telegram_ids", []) 
                                            
                                            # Nếu chat_ids bị lưu nhầm thành string thì chuyển về list
                                            if isinstance(chat_ids, str): chat_ids = [chat_ids]
                                            
                                            # Duyệt qua từng người để gửi
                                            for cid in chat_ids:
                                                send_telegram(f"🚨 CẢNH BÁO NHIỆT ĐỘ:\n{msg}", token, cid)         
                    if settings.get("enable_email", False):
                        send_email("CẢNH BÁO BẤT THƯỜNG KHO", f"Hệ thống phát hiện sự cố:\n{msg}", settings)     
                    if settings.get("enable_email", False):
                        send_email("CẢNH BÁO KHO", f"Hệ thống phát hiện sự cố:\n{msg}", settings)
                    if settings.get("enable_desktop", True):
                        send_desktop_notify("NGUY HIỂM!", msg)
            elif warning_nodes:
                current_cmd = "EARLY_WARNING"
            
            get_ref("/commands/alarm_type").set(current_cmd)
            time.sleep(INTERVAL)

        except Exception as e:
            print(f"❌ Lỗi: {e}")
            time.sleep(INTERVAL)

if __name__ == "__main__":
    run_realtime_inference()