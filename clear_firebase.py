from firebase_utils import get_ref

def wipe_all_data():
    print(" ĐANG XÓA TOÀN BỘ DỮ LIỆU TRÊN FIREBASE...")
    
    try:
        # 1. Xóa lịch sử đo đạc (Telemetry)
        print("   - Đang xóa /telemetry...")
        get_ref("/telemetry").delete()
       
        # 2. Xóa trạng thái hiện tại (State)
        print("   - Đang xóa /state...")
        get_ref("/state").delete()
        
        # 3. Xóa trạng thái AI (AI State)
        print("   - Đang xóa /ai...")
        get_ref("/ai").delete()
        
        # 4. Xóa lệnh điều khiển cũ
        print("   - Đang xóa /commands...")
        get_ref("/commands").delete()
        
        print("\n ĐÃ XÓA SẠCH! Firebase giờ trắng trơn.")
        
    except Exception as e:
        print(f" Lỗi khi xóa: {e}")

if __name__ == "__main__":
    xac_nhan = input("Bạn có chắc chắn muốn xóa sạch Firebase không? (y/n): ")
    if xac_nhan.lower() == 'y':
        wipe_all_data()
    else:
        print("Đã hủy thao tác.")