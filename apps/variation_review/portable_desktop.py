"""Primary-PC file picker: preflight, explicit scope confirmation, atomic import."""
import hashlib
import json
import re
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path
from portable import OUT, build, process_response, read_json, write_new, now

def main():
    root=tk.Tk();root.withdraw()
    path=filedialog.askopenfilename(title='휴대용 검토 답변 파일 선택',filetypes=[('검토 답변 JSON','*.json')])
    if not path:return
    data=Path(path).read_bytes()
    receipt=OUT/'receipts'/hashlib.sha256(data).hexdigest()
    receipt.mkdir(parents=True,exist_ok=True)
    if not (receipt/'response.json').exists(): (receipt/'response.json').write_bytes(data)
    applied=False
    try:
        bundle=read_json(path);pid=bundle.get('packet_id','')
        if not isinstance(pid,str) or not re.fullmatch('[0-9a-f]{64}',pid):raise ValueError('검토 묶음 ID가 올바르지 않습니다.')
        packet=OUT/pid[:16]/'packet.json'
        if not packet.exists():raise ValueError('원래 검토 묶음이 이 PC에 없습니다. HTML을 만든 PC에서 반영해 주세요.')
        report=process_response(path,packet)
        if report['accepted']==0:
            messagebox.showinfo('새 답변 없음',f"이미 반영된 답변 {report['duplicates']}건입니다. 추가 변경은 없습니다.");return
        if not messagebox.askyesno('검사 통과 — 원본 작업대에 반영',f"새 답변 이력 {report['accepted']}건, 이미 반영된 이력 {report['duplicates']}건입니다.\n\n새 답변을 이 PC의 검토 작업대에 반영할까요? 기존 판단은 변경 이력으로 보존됩니다."):
            return
        report=process_response(path,packet,apply=True)
        applied=True
        stamp=now().replace(':','').replace('.','')
        write_new(receipt/('applied_'+stamp+'.json'),report)
        # Regenerate a new immutable baseline for the next round; old packet retained.
        try:
            next_packet=build()
            followup='\n\n다음 검토 묶음:\n'+next_packet['html']
        except Exception:
            followup='\n\n답변 반영은 완료됐지만 다음 묶음 생성은 실패했습니다. 기존 답변 파일은 보존해 주세요.'
        messagebox.showinfo('답변 반영 완료',f"새 답변 이력 {report['accepted']}건을 반영했습니다.\n현재 로컬 앱을 새로고침하면 확인할 수 있습니다."+followup)
    except Exception as exc:
        stamp=now().replace(':','').replace('.','')
        try:write_new(receipt/('blocked_'+stamp+'.json'),dict(applied=applied,error=str(exc)))
        except OSError:pass
        messagebox.showerror('후속 기록 오류' if applied else '반영하지 않았습니다',str(exc)+('\n\n답변은 이미 반영됐습니다. 후속 파일을 확인해 주세요.' if applied else '\n\n답변 파일과 기존 판단을 보존했습니다. 충돌은 별도 검토가 필요합니다.'))
    finally:root.destroy()

if __name__=='__main__':main()
