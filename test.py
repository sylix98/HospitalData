import argparse
import json
import re
import time
import sys
import io
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

def parse_modal_text(modal_text, dname):
    cut_keywords = [
        "狀態說明", "※實際看診", "門診看診時間預估", "離開", "報到時間", "重整"
    ]
    for kw in cut_keywords:
        if kw in modal_text:
            modal_text = modal_text.split(kw)[0].strip()
            break

    lines = modal_text.splitlines()
    doctor, location, current, waiting, completed = "", "", "", "", ""
    patients = []

    for i, line in enumerate(lines):
        if "醫師" in line:
            doctor = line.strip().replace(" 醫師", "")
        elif "地點" in line:
            location = lines[i + 1].strip() if i + 1 < len(lines) else ""
        elif "目前叫號" in line:
            current = lines[i + 1].strip() if i + 1 < len(lines) else ""
        elif "等待人數" in line:
            waiting = lines[i + 1].strip() if i + 1 < len(lines) else ""
        elif "完診人數" in line:
            completed = lines[i + 1].strip() if i + 1 < len(lines) else ""

    # 分離科別與診間
    clinic_room = ""
    department_name = dname
    match = re.search(r"(\d+診)", dname)
    if match:
        clinic_room = match.group(1)
        department_name = dname.replace(clinic_room, "").strip()

    # 收集病患資料
    status_keywords = {"過號", "已報到", "看診中", "未報到", "優先號", "檢後再診"}
    i = 0
    while i < len(lines) - 1:
        line = lines[i].strip()
        next_line = lines[i + 1].strip()
        if line.isdigit() and next_line in status_keywords:
            patients.append({"number": int(line), "status": next_line})
            i += 2
        else:
            i += 1

    # 計算過號順序
    overdue_patients = [p["number"] for p in patients if p["status"] == "過號"]
    overdue_patients.sort()

    # 建立輸出資料
    timestamp = datetime.now()
    hour = timestamp.hour
    weekday = timestamp.weekday()
    time_slot = "morning" if hour < 12 else ("afternoon" if hour < 18 else "evening")

    results = []
    current_num = int(current) if current.isdigit() else None

    for p in patients:
        is_reported = 1 if p["status"] in ["已報到", "看診中"] else 0
        is_overdue = 1 if p["status"] == "過號" else 0
        overdue_order = overdue_patients.index(p["number"]) if is_overdue else ""
        number_gap = p["number"] - current_num if current_num else ""

        results.append({
            "timestamp": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "doctor": doctor,
            "location": location,
            "current_number": current,
            "patient_number": p["number"],
            "completed": completed,
            "waiting": waiting,
            "patient_status": p["status"],
            "is_reported": is_reported,
            "is_overdue": is_overdue,
            "overdue_order": overdue_order,
            "number_gap": number_gap,
            "hour": hour,
            "weekday": weekday,
            "time_slot": time_slot
        })

    return results


def get_modal_info(dept_keywords=None, doctor_keyword=None):
    results = []
    try:
        chrome_options = Options()
        chrome_options.add_argument('--headless')
        chrome_options.add_argument('--no-sandbox')
        chrome_options.add_argument('--disable-dev-shm-usage')

        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)
        url = "https://www.kmugh.org.tw/Web/WebRegistration/OPDSeq/ProcessMain?lang=twtw"
        driver.get(url)
        time.sleep(3)

        blocks = driver.find_elements(By.CLASS_NAME, "c_table")

        for idx, block in enumerate(blocks):
            try:
                block_text = block.text.strip()
                dname = block.get_attribute("data-dname") or ""

                if dept_keywords and not any(kw in dname for kw in dept_keywords):
                    continue
                if doctor_keyword and doctor_keyword not in block_text:
                    continue

                # ✅ 結束看診判斷
                try:
                    status_span = block.find_element(By.CSS_SELECTOR, "span.Title.CurrentSeq")
                    if status_span and "結束看診" in status_span.text:
                        doctor = ""
                        lines = block_text.splitlines()
                        for i, line in enumerate(lines):
                            if "醫師" in line and i + 1 < len(lines):
                                doctor = lines[i + 1].strip()
                                break

                        clinic_room = ""
                        department_name = dname
                        match = re.search(r"(\d+診)", dname)
                        if match:
                            clinic_room = match.group(1)
                            department_name = dname.replace(clinic_room, "").strip()

                        results.append({
                            "department": department_name,
                            "clinic_room": clinic_room,
                            "doctor": doctor,
                            "location": "",
                            "current_number": "結束看診",
                            "waiting": "",
                            "completed": "",
                            "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "patients": []
                        })
                        continue
                except:
                    pass

                driver.execute_script("arguments[0].scrollIntoView({behavior: 'instant', block: 'center'});", block)
                time.sleep(0.5)
                driver.execute_script("arguments[0].click();", block)
                time.sleep(2)

                WebDriverWait(driver, 5).until(EC.visibility_of_element_located((By.CLASS_NAME, "modal")))
                modal = driver.find_element(By.CLASS_NAME, "modal")
                modal_text = modal.text.strip()

                if modal_text:
                    data_dict = parse_modal_text(modal_text, dname)
                    results.append(data_dict)

                try:
                    close_btn = driver.find_element(By.XPATH, "//button[contains(text(), '離開畫面')]")
                    close_btn.click()
                except:
                    pass

                time.sleep(1)

            except Exception as inner_e:
                results.append({
                    "title": block.text.strip() or f"診間 {idx+1}",
                    "error": str(inner_e)
                })

        driver.quit()
    except Exception as e:
        print(json.dumps({"error": f"主流程發生錯誤：{str(e)}"}))
        return []

    return results

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="高醫岡山醫院看診進度爬蟲 (n8n用)")
    parser.add_argument("--dept", nargs='+', help="指定一或多個科別關鍵字（例如：小兒科 骨科）")
    parser.add_argument("--doctor", help="指定醫師關鍵字（例如：陳）")
    args = parser.parse_args()

    data = get_modal_info(dept_keywords=args.dept, doctor_keyword=args.doctor)
    print(json.dumps(data, ensure_ascii=False, indent=2))
