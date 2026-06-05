import csv
from collections import Counter

rows = []
with open('evaluation_result.csv', newline='', encoding='utf-8-sig') as f:
    for r in csv.DictReader(f):
        rows.append(r)

total = len(rows)

# LLM 分數分布
llm_counts = Counter(int(r['LLM_Score']) for r in rows)

# BERT 分數區間
bert_ranges = {'0.0-0.3': 0, '0.3-0.5': 0, '0.5-0.7': 0, '0.7-0.9': 0, '0.9-1.0': 0}
for r in rows:
    b = float(r['BERT_Score'])
    if b < 0.3:   bert_ranges['0.0-0.3'] += 1
    elif b < 0.5: bert_ranges['0.3-0.5'] += 1
    elif b < 0.7: bert_ranges['0.5-0.7'] += 1
    elif b < 0.9: bert_ranges['0.7-0.9'] += 1
    else:         bert_ranges['0.9-1.0'] += 1

# 無效回應、答非所問
invalid = sum(1 for r in rows if '無效回應' in r['LLM_Reason'])
wrong   = sum(1 for r in rows if int(r['LLM_Score']) == 1 and '無效回應' not in r['LLM_Reason'])
bert_zero = sum(1 for r in rows if float(r['BERT_Score']) == 0.0)

print(f'總題數: {total}')
print()
print('=== LLM 分數分布 ===')
for s in range(1, 6):
    cnt = llm_counts.get(s, 0)
    pct = cnt / total * 100
    bar = '#' * int(pct / 2)
    print(f'  {s}分: {cnt:4d} 題 ({pct:5.1f}%) {bar}')

print()
print('=== BERT 分數區間 ===')
for k, v in bert_ranges.items():
    pct = v / total * 100
    bar = '#' * int(pct / 2)
    print(f'  {k}: {v:4d} 題 ({pct:5.1f}%) {bar}')

print()
print(f'無效回應 (API 無法回答) : {invalid:4d} 題 ({invalid/total*100:.1f}%)')
print(f'答非所問 (LLM=1 非無效) : {wrong:4d} 題 ({wrong/total*100:.1f}%)')
print(f'BERT=0 題數             : {bert_zero:4d} 題 ({bert_zero/total*100:.1f}%)')

print()
print('=== LLM 2分以下 範例（前5筆）===')
low = [r for r in rows if int(r['LLM_Score']) <= 2 and '無效回應' not in r['LLM_Reason']][:5]
for r in low:
    q = r['問題'][:35]
    a = r['實際回答'][:45]
    reason = r['LLM_Reason'][:55]
    score = r['LLM_Score']
    print(f'  [{score}分] Q: {q}')
    print(f'        A: {a}')
    print(f'        理由: {reason}')
    print()
