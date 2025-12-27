import subprocess
import sys
import time
import os

def main():
    print("="*50)
    print("🚀 KHỞI ĐỘNG HỆ THỐNG AI IOT")
    print("="*50)

    processes = []

    try:
        print("   Starting: realtime_infer.py...")
        p_ai = subprocess.Popen([sys.executable, "realtime_infer.py"])
        processes.append(p_ai)
        
        print("   Starting: sync_firebase.py...")
        p_sync = subprocess.Popen([sys.executable, "sync_firebase.py"])
        processes.append(p_sync)

        print("   Starting: Dashboard...")
        # Thêm tham số cấu hình để tắt cảnh báo rác
        p_dash = subprocess.Popen([
            sys.executable, "-m", "streamlit", "run", "dashboard.py", 
            "--logger.level=error", 
            "--client.showErrorDetails=false",
            "--server.headless=true"
        ])
        processes.append(p_dash)

        print("\n✅ TẤT CẢ DỊCH VỤ ĐÃ CHẠY NỀN!")
        print("👉 Nhấn [Ctrl + C] tại đây để tắt toàn bộ hệ thống.\n")
        print("-" * 50)

        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\n\n🛑 ĐANG TẮT HỆ THỐNG...")
        for p in processes:
            p.terminate()
        print("✅ Đã tắt hoàn toàn. Tạm biệt!")
if __name__ == "__main__":
    main()