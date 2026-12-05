/* Display-only orthographic syllables. No inferred pronunciation or timestamps. */
(function (root) {
  'use strict';
  function escape(value) {
    return String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }
  function describe(text, start = null, end = null) {
    const chars = Array.from(String(text ?? ''));
    let ordinal = 0;
    const tokens = chars.map((label, index) => {
      const isSyllable = /^[가-힣]$/u.test(label);
      return {label, char_start:index, char_end:index+1,
        ordinal:isSyllable ? ++ordinal : null,
        target:Number.isInteger(start) && Number.isInteger(end) && index >= start && index <= end,
        start_seconds:null, end_seconds:null};
    });
    return {source:'orthographic_reference', human_verified:false, count:ordinal, tokens};
  }
  function timingHtml(id) {
    const record=root.SyllableTimingRecords?.[id];
    if(!record)return '';
    const rows=record.rows||[];
    const table=rows.length?`<table style="width:100%;text-align:left;font-size:14px"><thead><tr><th>참조 음절</th><th>시작–끝(초)</th><th>길이(초)</th><th>모음핵 후보(초)</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${escape(r.word)} · <b>${escape(r.label)}</b></td><td>${r.start.toFixed(3)}–${r.end.toFixed(3)}</td><td>${r.duration_seconds.toFixed(3)}</td><td>${r.vowel_start.toFixed(3)}–${r.vowel_end.toFixed(3)}</td></tr>`).join('')}</tbody></table>`:'<p>시간 연결 보류</p>';
    const grid=record.textgrid_href?`<p><a href="${escape(record.textgrid_href)}" download>추가 티어 TextGrid 받기</a><br><small>${record.enriched_textgrid_coordinate_system==='original_alignment_seconds'?'TextGrid는 원 정렬 시간축입니다. 아래 표의 재생 클립 시간축과 구별하세요.':'TextGrid는 재생 클립 시간축입니다.'}</small></p>`:'';
    return `<section class="syllable-timings"><h3>음절 시간 후보 · ${rows.length}개 연결</h3><p><small>현재 음성 재생 파일 기준 초 · 기존 정렬에서 연결 · 실제 음절 경계 미확인</small></p>${grid}${table}${record.holds?.length?`<details><summary>연결 보류 ${record.holds.length}건</summary><ul>${record.holds.map(h=>`<li>${escape(h.word||'발화')}: ${escape(h.reason)}</li>`).join('')}</ul></details>`:''}</section>`;
  }
  function html(text, start = null, end = null, id = null) {
    const data = describe(text, start, end);
    const tokens = data.tokens.map(t => t.ordinal === null ? escape(t.label) :
      `<span style="display:inline-block;border:1px solid #b6c8cc;border-radius:5px;padding:2px 6px;margin:2px;${t.target?'background:#ffe093;':''}" data-char-start="${t.char_start}"><small>${t.ordinal}</small> ${escape(t.label)}</span>`).join('');
    return `<section class="syllable-labels" aria-label="표기 기준 음절 라벨"><p><b>표기 음절 ${data.count}개</b> · <small>전사 기준 · 시간 경계 및 실제 발음 미확인</small></p><div style="white-space:pre-wrap;line-height:2.2">${tokens}</div></section>`+timingHtml(id);
  }
  const api = {describe, html};
  root.SyllableLabels = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(globalThis);
