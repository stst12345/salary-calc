/* 직장인 돈 계산기 — 계산 엔진 + UI (2026.12 기준, 모든 계산은 브라우저 안에서) */
(function () {
  'use strict';

  /* ────────────────────────────── 유틸 ────────────────────────────── */
  const $ = (id) => document.getElementById(id);
  const nf = new Intl.NumberFormat('ko-KR');
  const won = (n) => nf.format(Math.round(n)) + '원';
  const num = (n) => nf.format(Math.round(n));
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const floor = Math.floor;

  function parseDate(v) {
    if (!v) return null;
    const [y, m, d] = v.split('-').map(Number);
    if (!y || !m || !d) return null;
    const dt = new Date(y, m - 1, d);
    return isNaN(dt.getTime()) ? null : dt;
  }
  function iso(dt) {
    const p = (n) => String(n).padStart(2, '0');
    return dt.getFullYear() + '-' + p(dt.getMonth() + 1) + '-' + p(dt.getDate());
  }
  function addMonths(dt, n) {
    const d = new Date(dt.getTime());
    const day = d.getDate();
    d.setMonth(d.getMonth() + n);
    if (d.getDate() !== day) d.setDate(0); // 3/31 → 2/28 등 월말 보정
    return d;
  }
  const MS_DAY = 86400000;
  /** a → b 역일수 (b - a) */
  const diffDays = (a, b) => Math.round((b.getTime() - a.getTime()) / MS_DAY);
  function manwonText(wonValue) {
    const n = Math.round(wonValue);
    if (n === 0) return '0원';
    const eok = floor(n / 100000000);
    const man = Math.round((n % 100000000) / 10000);
    if (eok && man) return nf.format(eok) + '억 ' + nf.format(man) + '만원';
    if (eok) return nf.format(eok) + '억원';
    return nf.format(man) + '만원';
  }

  /* ─────────────────────── 2026년 요율 (검증 완료) ─────────────────────── */
  /* 출처: 국민연금공단·4대사회보험 정보연계센터·국민건강보험공단 2026년 안내,
     소득세법 시행령 별표 2(2026.2.27 개정), 고용보험법 시행령 제68조 */
  const RATES = {
    year: 2026,
    pension: { total: 0.095, employee: 0.0475, baseMin: 410000, baseMax: 6590000 },
    health: { total: 0.0719, employee: 0.03595, baseLo: 280667, baseHi: 127725731 },
    care: { total: 0.009448, ofHealth: 0.1314 }, // 건강보험료 × 13.14%, 근로자 절반
    employment: { unemployment: 0.018, employee: 0.009 },
    minWage: 10320, // 2026년 적용 최저임금 시급
    unemployment: {
      2026: { dailyMax: 68100, baseMax: 113500, minWage: 10320, label: '2026년 이직자' },
      2025: { dailyMax: 66000, baseMax: 110000, minWage: 10030, label: '2025년 이직자' }
    },
    // 소득세 기본세율 (소득세법 제55조): [과세표준 상한, 세율, 누진공제]
    brackets: [
      [14000000, 0.06, 0],
      [50000000, 0.15, 1260000],
      [88000000, 0.24, 5760000],
      [150000000, 0.35, 15440000],
      [300000000, 0.38, 19940000],
      [500000000, 0.4, 25940000],
      [1000000000, 0.42, 35940000],
      [Infinity, 0.45, 65940000]
    ]
  };

  function incomeTaxByBracket(taxBase) {
    if (taxBase <= 0) return 0;
    for (const [cap, rate, prog] of RATES.brackets) {
      if (taxBase <= cap) return Math.max(0, taxBase * rate - prog);
    }
    return 0;
  }

  /* ───────────────── 근로소득 간이세액표 (별표 2 원문) ───────────────── */
  let TABLE = null;
  function table() {
    if (TABLE) return TABLE;
    const src = window.WITHHOLDING_2026;
    if (!src) throw new Error('간이세액표 데이터(data/withholding-2026.js)를 불러오지 못했습니다.');
    const starts = [];
    const values = [];
    for (const chunk of src.data.split(';')) {
      const [s, v] = chunk.split(':');
      starts.push(Number(s) * 1000); // 천원 → 원
      values.push(v.split(',').map(Number));
    }
    TABLE = {
      starts,
      values,
      at10m: src.at10m || null,
      childCredit: src.childCredit || { one: 20830, two: 45830, extra: 33330 }
    };
    return TABLE;
  }

  /** 공제대상가족 수(1~11명)별 월 소득세 — 간이세액표 값 그대로 */
  function withholdingTableTax(taxableMonthly, family) {
    const t = table();
    const f = clamp(Math.round(family), 1, 11) - 1;
    const w = Math.max(0, Math.round(taxableMonthly));
    if (w < t.starts[0]) return 0; // 표 시작(월 77만원) 미만은 0원
    if (w >= 10000000) {
      // 10,000천원 초과 구간은 별표 2 제6호 산식. 초과분은 그 구간의 시작액 기준이다.
      const base = t.at10m ? t.at10m[f] : t.values[t.values.length - 1][f];
      if (w === 10000000) return base;
      if (w <= 14000000) return base + (w - 10000000) * 0.98 * 0.35 + 25000;
      if (w <= 28000000) return base + 1397000 + (w - 14000000) * 0.98 * 0.38;
      if (w <= 30000000) return base + 6610600 + (w - 28000000) * 0.98 * 0.4;
      if (w <= 45000000) return base + 7394600 + (w - 30000000) * 0.4;
      if (w <= 87000000) return base + 13394600 + (w - 45000000) * 0.42;
      return base + 31034600 + (w - 87000000) * 0.45;
    }
    // 이진 탐색: starts[i] <= w < starts[i+1]
    let lo = 0;
    let hi = t.starts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (t.starts[mid] <= w) lo = mid;
      else hi = mid - 1;
    }
    return t.values[lo][f];
  }

  /** 8세 이상 20세 이하 자녀 수에 따른 월 세액공제 (별표 2 제3호) */
  function childCredit(childCount) {
    const c = clamp(Math.round(childCount), 0, 10);
    if (!c) return 0;
    const k = table().childCredit;
    if (c === 1) return k.one;
    if (c === 2) return k.two;
    return k.two + (c - 2) * k.extra;
  }

  /* ─────────────────────── 실수령액 계산 ─────────────────────── */
  /**
   * @param {{monthlyGross:number, nonTaxable:number, family:number, children:number}} input
   *   family = 공제대상가족 수(본인 포함, 1~11), children = 8~20세 자녀 수
   */
  function calcNet(input) {
    const gross = Math.max(0, Math.round(input.monthlyGross || 0));
    if (gross === 0) {
      return { gross: 0, nonTax: 0, taxable: 0, family: clamp(Math.round(input.family || 1), 1, 11), children: 0,
        pension: 0, health: 0, care: 0, employment: 0, insurance: 0, incomeTax: 0, localTax: 0,
        taxBeforeCredit: 0, taxCredit: 0, totalDeduction: 0, net: 0,
        annualGross: 0, annualNet: 0, deductionRate: 0 };
    }
    const nonTax = clamp(Math.round(input.nonTaxable || 0), 0, gross);
    const taxable = Math.max(0, gross - nonTax);
    const family = clamp(Math.round(input.family || 1), 1, 11);
    const children = clamp(Math.round(input.children || 0), 0, family - 1);

    // 국민연금: 기준소득월액(천원 미만 절사, 상·하한) × 4.75%
    const pensionBase = clamp(floor(taxable / 1000) * 1000, RATES.pension.baseMin, RATES.pension.baseMax);
    const pension = floor(pensionBase * RATES.pension.employee);
    // 건강보험: 보수월액 × 3.595% / 장기요양: 건강보험료 × 13.14%
    const healthBase = clamp(taxable, RATES.health.baseLo, RATES.health.baseHi);
    const health = floor(healthBase * RATES.health.employee);
    const care = floor(health * RATES.care.ofHealth);
    // 고용보험: 보수월액 × 0.9%
    const employment = floor(taxable * RATES.employment.employee);
    // 소득세(간이세액표) − 자녀세액공제, 지방소득세 10%
    const taxBeforeCredit = withholdingTableTax(taxable, family);
    const incomeTax = Math.max(0, floor(taxBeforeCredit - childCredit(children)));
    const localTax = floor(incomeTax * 0.1);

    const insurance = pension + health + care + employment;
    const totalDeduction = insurance + incomeTax + localTax;
    const net = gross - totalDeduction;

    return {
      gross, nonTax, taxable, family, children,
      pension, health, care, employment, insurance,
      incomeTax, localTax, taxBeforeCredit, taxCredit: childCredit(children),
      totalDeduction, net,
      annualGross: gross * 12,
      annualNet: net * 12,
      deductionRate: gross ? totalDeduction / gross : 0
    };
  }

  /* ─────────────────────── 퇴직금·퇴직소득세 ─────────────────────── */
  /** 근속연수공제 (소득세법 제48조, 2023.1.1 개정) */
  function serviceYearsDeduction(years) {
    if (years <= 5) return 1000000 * years;
    if (years <= 10) return 5000000 + 2000000 * (years - 5);
    if (years <= 20) return 15000000 + 2500000 * (years - 10);
    return 40000000 + 3000000 * (years - 20);
  }
  /** 환산급여공제 (소득세법 제48조) */
  function convertedSalaryDeduction(converted) {
    if (converted <= 8000000) return converted;
    if (converted <= 70000000) return 8000000 + (converted - 8000000) * 0.6;
    if (converted <= 100000000) return 45200000 + (converted - 70000000) * 0.55;
    if (converted <= 300000000) return 61700000 + (converted - 100000000) * 0.45;
    return 151700000 + (converted - 300000000) * 0.35;
  }

  /** 퇴직소득세 — 연분연승법 */
  function retirementTax(amount, serviceDays) {
    const severance = Math.max(0, Math.round(amount));
    const years = Math.max(1, Math.ceil(serviceDays / 365)); // 1년 미만은 1년으로 올림(별표 2 제1호)
    const ded1 = Math.min(severance, serviceYearsDeduction(years));
    const afterDed = Math.max(0, severance - ded1);
    // 환산급여·공제는 소수점을 살려 두고 마지막 세액에서만 원 미만을 버린다(연분연승)
    const converted = (afterDed / years) * 12;
    const ded2 = Math.min(converted, convertedSalaryDeduction(converted));
    const taxBase = Math.max(0, converted - ded2);
    const convertedTax = incomeTaxByBracket(taxBase);
    const incomeTax = floor((convertedTax / 12) * years + 1e-6); // 부동소수 오차 보정
    const localTax = floor(incomeTax * 0.1 + 1e-6);
    return {
      years, ded1, converted, ded2, taxBase, convertedTax,
      incomeTax, localTax, totalTax: incomeTax + localTax,
      net: severance - incomeTax - localTax
    };
  }

  /**
   * 퇴직금 — 근로자퇴직급여 보장법 제8조
   * 1일 평균임금 = (3개월 임금총액 + 상여 3/12 + 연차수당 3/12) ÷ 3개월 총일수
   */
  function calcSeverance(input) {
    const join = parseDate(input.join);
    const leave = parseDate(input.leave);
    if (!join || !leave || leave <= join) {
      return { ok: false, reason: '퇴사일이 입사일보다 뒤여야 합니다.' };
    }
    const serviceDays = diffDays(join, leave); // 퇴사일은 마지막 근무일의 다음 날 → 재직일수 = 차이
    const periodStart = addMonths(leave, -3);
    const periodDays = diffDays(periodStart, leave); // 퇴직일(사유발생일)은 제외
    const pay3 = Math.max(0, Math.round(input.pay3 || 0));
    const bonus = Math.max(0, Math.round(input.bonus || 0));
    const al = Math.max(0, Math.round(input.al || 0));
    const bonusShare = bonus * (3 / 12);
    const alShare = al * (3 / 12);
    const wageTotal = pay3 + bonusShare + alShare;
    const avgDaily = periodDays > 0 ? wageTotal / periodDays : 0;
    const severance = Math.round(avgDaily * 30 * (serviceDays / 365));
    const years = Math.max(1, Math.ceil(serviceDays / 365));
    const tax = retirementTax(severance, serviceDays);
    return {
      ok: true, serviceDays, periodStart: iso(periodStart), periodEnd: iso(new Date(leave.getTime() - MS_DAY)),
      periodDays, pay3, bonusShare, alShare, wageTotal, avgDaily, severance, years, tax,
      eligible: serviceDays >= 365
    };
  }

  /* ─────────────────────── 실업급여(구직급여) ─────────────────────── */
  const UNEMP_DAYS = [
    // [가입기간 상한(개월), 50세 미만, 50세 이상·장애인]
    [12, 120, 120],
    [36, 150, 180],
    [60, 180, 210],
    [120, 210, 240],
    [Infinity, 240, 270]
  ];
  function unemploymentDays(insuredMonths, over50) {
    for (const [cap, young, old] of UNEMP_DAYS) {
      if (insuredMonths < cap) return over50 ? old : young;
    }
    return over50 ? 270 : 240;
  }

  /**
   * @param {{leave:string, pay3:number, insuredMonths:number, over50:boolean, dailyHours:number}} input
   */
  function calcUnemployment(input) {
    const leave = parseDate(input.leave) || new Date();
    const year = leave.getFullYear();
    const rule = year <= 2025 ? RATES.unemployment[2025] : RATES.unemployment[2026];
    const periodStart = addMonths(leave, -3);
    const periodDays = diffDays(periodStart, leave);
    const pay3 = Math.max(0, Math.round(input.pay3 || 0));
    const hours = clamp(Math.round(input.dailyHours || 8), 1, 8);
    const insuredMonths = Math.max(0, Math.round(input.insuredMonths || 0));

    const baseDaily = periodDays > 0 ? pay3 / periodDays : 0;
    const cappedBase = Math.min(baseDaily, rule.baseMax);
    const raw = floor(cappedBase * 0.6);
    const lower = floor(rule.minWage * hours * 0.8);
    const upper = rule.dailyMax;
    const daily = clamp(raw, lower, upper);
    // 기초일액 상한에 걸리면 상한액 적용으로 본다(113,500 × 60% = 68,100)
    const applied = baseDaily > rule.baseMax ? 'upper' : raw < lower ? 'lower' : 'mid';
    const days = unemploymentDays(insuredMonths, !!input.over50);
    const total = daily * days;
    return {
      rule, ruleLabel: rule.label, year, periodStart: iso(periodStart), periodEnd: iso(new Date(leave.getTime() - MS_DAY)),
      periodDays, baseDaily, cappedBase, raw, lower, upper, daily, applied,
      days, total, monthEquiv: daily * 30,
      eligibleMonths: insuredMonths
    };
  }

  /* ─────────────────────── UI ─────────────────────── */
  function segValue(name, fallback) {
    const el = document.querySelector('input[name="' + name + '"]:checked');
    return el ? el.value : fallback;
  }
  function numVal(id, fallback) {
    const el = $(id);
    if (!el) return fallback;
    const v = Number(String(el.value).replace(/[^\d.-]/g, ''));
    return isNaN(v) ? fallback : v;
  }
  function setText(id, text) {
    const el = $(id);
    if (el) el.textContent = text;
  }
  /** 금액 입력에 천 단위 콤마를 넣고 커서 위치를 지킨다 */
  function formatMoney(el) {
    if (!el) return;
    const raw = el.value;
    const caret = el.selectionStart == null ? raw.length : el.selectionStart;
    const digitsBefore = raw.slice(0, caret).replace(/\D/g, '').length;
    const digits = raw.replace(/\D/g, '').replace(/^0+(?=\d)/, '');
    const next = digits ? Number(digits).toLocaleString('ko-KR') : '';
    if (next === raw) return;
    el.value = next;
    let pos = 0;
    let seen = 0;
    while (pos < next.length && seen < digitsBefore) {
      if (/\d/.test(next[pos])) seen += 1;
      pos += 1;
    }
    try { el.setSelectionRange(pos, pos); } catch (e) { /* noop */ }
  }
  function formatAllMoney(root) {
    (root || document).querySelectorAll('input.js-amount').forEach(formatMoney);
  }

  function copyTo(id, text, noteId) {
    const done = () => setText(noteId, '복사했습니다. 붙여넣기 해 보세요.');
    const fail = () => setText(noteId, '복사가 안 되면 화면의 숫자를 직접 적어 주세요.');
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(fail);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); done(); } catch (e) { fail(); }
      document.body.removeChild(ta);
    }
  }

  /* 01 실수령액 */
  function amountLabel(mode) {
    return mode === 'annual' ? '세전 연봉' : '세전 월급';
  }
  function renderChips(mode) {
    const box = $('amount-chips');
    if (!box) return;
    const list = mode === 'annual'
      ? [[36000000, '3,600만'], [50000000, '5,000만'], [70000000, '7,000만'], [100000000, '1억']]
      : [[3000000, '300만'], [4000000, '400만'], [5000000, '500만'], [7000000, '700만']];
    box.innerHTML = list.map(([v, label]) =>
      '<button type="button" class="chip" data-amount="' + v + '">' + label + '</button>').join('');
  }

  let currentMode = 'annual';
  function updateNet() {
    const mode = segValue('mode', 'annual');
    const spouse = Number(segValue('spouse', '0'));
    const dependents = clamp(numVal('dependents', 0), 0, 8);
    const children = clamp(numVal('children', 0), 0, 5);
    const amount = Math.max(0, numVal('amount', 0));
    const monthlyGross = mode === 'annual' ? amount / 12 : amount;
    const family = clamp(1 + spouse + dependents, 1, 11);

    const r = calcNet({
      monthlyGross: monthlyGross,
      nonTaxable: numVal('nontax', 0),
      family,
      children: Math.min(children, family - 1)
    });

    setText('amount-label', amountLabel(mode));
    setText('amount-hint', mode === 'annual'
      ? '월 ' + won(monthlyGross) + ' · 연봉에 식대 같은 비과세 항목이 포함돼 있다면 아래에 적어 주세요.'
      : '연 ' + manwonText(monthlyGross * 12) + ' · 월급에 식대가 포함돼 있다면 아래 비과세액에 적어 주세요.');

    setText('net-pay', num(r.net));
    setText('net-year', won(r.annualNet));
    setText('gross-month', won(r.gross));
    setText('res-sub', (mode === 'annual' ? '연봉 ' + manwonText(amount) : '월급 ' + manwonText(amount)) +
      ' · 공제대상가족 ' + family + '명' + (r.children ? ' · 자녀 ' + r.children + '명' : ''));
    setText('ded-badge', '공제율 ' + (r.deductionRate * 100).toFixed(1) + '%');

    setText('ded-pension', num(r.pension));
    setText('ded-health', num(r.health));
    setText('ded-care', num(r.care));
    setText('ded-emp', num(r.employment));
    setText('ded-income', num(r.incomeTax));
    setText('ded-local', num(r.localTax));
    setText('ded-total', num(r.totalDeduction));
    setText('ded-rate', (r.deductionRate * 100).toFixed(1) + '%');
    const bar = $('ded-bar');
    if (bar) bar.style.setProperty('--w', Math.min(100, r.deductionRate * 100).toFixed(1) + '%');
    if (bar) bar.style.width = Math.min(100, r.deductionRate * 100).toFixed(1) + '%';

    const insuranceRate = r.taxable ? r.insurance / r.taxable : 0;
    setText('ded-note', '과세 월급여 ' + won(r.taxable) + ' 기준 · 4대보험 ' + won(r.insurance) +
      ' + 세금 ' + won(r.incomeTax + r.localTax) + ' (과세급여의 ' + (insuranceRate * 100).toFixed(1) + '%)');

    // 조언
    const advice = [];
    const ratio = r.gross ? r.net / r.gross : 0;
    advice.push('월 총급여 ' + won(r.gross) + ' 중 ' + (ratio * 100).toFixed(1) + '%가 통장에 들어옵니다. 1년이면 ' + won(r.annualNet) + '입니다.');
    if (r.nonTax < 200000) {
      advice.push('식대 비과세 한도는 월 20만원입니다. 지금 ' + won(r.nonTax) + '만 반영돼 ' + won(200000 - r.nonTax) + '만큼 더 비과세로 돌릴 여지가 있습니다(회사 규정에 따라 다름).');
    }
    if (r.children === 0 && family >= 3) {
      advice.push('배우자·부양가족은 등록돼 있는데 20세 이하 자녀가 0명입니다. 자녀가 있다면 자녀 수를 넣으면 세액공제가 붙습니다.');
    }
    if (r.incomeTax === 0) {
      advice.push('과세급여가 낮아 소득세가 0원인 구간입니다. 4대보험만 빠집니다.');
    }
    if (r.taxable > RATES.pension.baseMax) {
      advice.push('국민연금은 기준소득월액 상한 659만원까지만 부과되어, 실제 부담률이 4.75%보다 낮아집니다.');
    }
    const adv = $('net-advice');
    if (adv) adv.innerHTML = advice.map((a) => '<li>' + a + '</li>').join('');
  }

  /* 02 퇴직금 */
  function updateSeverance() {
    const r = calcSeverance({
      join: $('join').value,
      leave: $('leave-date').value,
      pay3: numVal('sev-pay3', 0),
      bonus: numVal('sev-bonus', 0),
      al: numVal('sev-al', 0)
    });
    if (!r.ok) {
      setText('sev-sub', r.reason);
      setText('sev-total', '-');
      setText('sev-avg', '-');
      setText('sev-days', '-');
      setText('sev-years-badge', '-');
      return;
    }
    setText('sev-sub', r.periodStart + ' ~ ' + r.periodEnd + ' (' + r.periodDays + '일) 기준 평균임금');
    setText('sev-total', num(r.severance));
    setText('sev-avg', won(r.avgDaily));
    setText('sev-days', num(r.serviceDays));
    setText('sev-years-badge', '근속 ' + r.years + '년');
    setText('sev-period-hint', '재직일수 ' + num(r.serviceDays) + '일 (' + (r.serviceDays / 365).toFixed(1) + '년) · 1년 이상이면 퇴직금 대상입니다.');

    setText('sev-income', num(r.severance));
    setText('sev-ded1', '-' + num(r.tax.ded1));
    setText('sev-conv', num(r.tax.converted));
    setText('sev-ded2', '-' + num(r.tax.ded2));
    setText('sev-taxbase', num(r.tax.taxBase));
    setText('sev-tax2', num(r.tax.incomeTax));
    setText('sev-local', num(r.tax.localTax));
    setText('sev-net', num(r.tax.net));

    const advice = [];
    if (!r.eligible) {
      advice.push('계속근로 1년(365일) 미만이라 법정 퇴직금 대상이 아닙니다. 다만 회사 규정이 더 좋으면 그에 따릅니다.');
    }
    advice.push('적용 세율은 환산급여 ' + won(r.tax.converted) + ' 기준이며, 퇴직소득세 ' + won(r.tax.incomeTax) + ' + 지방소득세 ' + won(r.tax.localTax) + '입니다.');
    if (r.bonusShare > 0 || r.alShare > 0) {
      const parts = [];
      if (r.bonusShare > 0) parts.push('상여금 ' + won(r.bonusShare));
      if (r.alShare > 0) parts.push('연차수당 ' + won(r.alShare));
      advice.push('3개월 급여 외에 ' + parts.join(', ') + '을 평균임금에 반영했습니다(각 12분의 3).');
    }
    advice.push('IRP로 옮겨 연금으로 받으면 퇴직소득세의 30~50%를 감면받을 수 있습니다(연금 수령 기간에 따라).');
    const box = $('sev-advice');
    if (box) box.innerHTML = advice.map((a) => '<li>' + a + '</li>').join('');
  }

  /* 02 실업급여 */
  function updateUnemployment() {
    const r = calcUnemployment({
      leave: $('ue-leave').value,
      pay3: numVal('ue-pay3', 0),
      insuredMonths: numVal('ue-years', 0) * 12 + numVal('ue-months', 0),
      over50: segValue('ue-age', '0') === '1',
      dailyHours: numVal('ue-hours', 8)
    });
    setText('ue-daily', num(r.daily));
    setText('ue-base', won(r.baseDaily));
    setText('ue-month', won(r.monthEquiv));
    setText('ue-days', r.days + '일');
    setText('ue-total', won(r.total));
    setText('ue-sub', r.ruleLabel + ' · 기준 ' + r.periodStart + '~' + r.periodEnd + ' (' + r.periodDays + '일)');
    const tag = $('ue-tag');
    const labels = { lower: '하한액 적용', upper: '상한액 적용', mid: '평균임금 60% 적용' };
    const cls = { lower: 'lower', upper: 'upper', mid: 'mid' };
    if (tag) { tag.textContent = labels[r.applied]; tag.className = 'res-badge tag ' + cls[r.applied]; }

    const advice = [];
    if (r.insuredMonths < 12) {
      advice.push('고용보험 가입기간이 1년 미만입니다. 이직 전 18개월 중 180일 이상 요건을 채웠는지 고용센터에서 확인해야 합니다.');
    }
    advice.push('1일 ' + num(r.daily) + '원 × ' + r.days + '일 = ' + won(r.total) + '. 신청 후 7일 대기기간을 거쳐 지급됩니다.');
    advice.push('수급 자격은 권고사직·계약만료 등 비자발적 이직이 원칙이고, 자발적 퇴사는 예외 사유가 있어야 인정됩니다.');
    advice.push('실업급여는 비과세라 세금이 붙지 않고, 건강보험료 산정 소득에도 들어가지 않습니다.');
    const box = $('ue-advice');
    if (box) box.innerHTML = advice.map((a) => '<li>' + a + '</li>').join('');
  }

  /* 03 연봉별 비교표 */
  const COMPARE_SALARIES = [3000, 3600, 4200, 5000, 6000, 7000, 8000, 10000, 12000, 15000, 20000];
  function renderCompare() {
    const body = $('compare-body');
    if (!body) return;
    const rows = COMPARE_SALARIES.map((man) => {
      const annual = man * 10000;
      const monthly = annual / 12;
      const one = calcNet({ monthlyGross: monthly, nonTaxable: 200000, family: 1, children: 0 });
      const four = calcNet({ monthlyGross: monthly, nonTaxable: 200000, family: 4, children: 2 });
      return '<tr><th scope="row">' + man.toLocaleString('ko-KR') + '만원</th>' +
        '<td><b>' + num(one.net) + '</b></td>' +
        '<td class="muted">' + (one.deductionRate * 100).toFixed(1) + '%</td>' +
        '<td><b>' + num(four.net) + '</b></td>' +
        '<td class="muted">' + (four.deductionRate * 100).toFixed(1) + '%</td>' +
        '<td>' + manwonText(four.annualNet) + '</td></tr>';
    });
    body.innerHTML = rows.join('');
  }

  /* 이벤트 */
  function initNet() {
    const form = $('net-form');
    if (!form) return;
    renderChips(currentMode);
    form.addEventListener('input', (e) => {
      if (e.target.classList.contains('js-amount')) formatMoney(e.target);
      if (e.target.id === 'amount' || e.target.id === 'nontax' || e.target.id === 'dependents' || e.target.id === 'children') updateNet();
    });
    form.addEventListener('change', (e) => {
      if (e.target.name === 'mode') {
        const next = e.target.value;
        const amountEl = $('amount');
        const cur = Math.max(0, numVal('amount', 0));
        // 기준을 바꾸면 같은 실질 금액이 되도록 환산 (연봉 ↔ 월급)
        const converted = next === 'monthly' ? Math.round(cur / 12) : cur * 12;
        amountEl.value = String(converted || (next === 'monthly' ? 4166667 : 50000000));
        formatMoney(amountEl);
        currentMode = next;
        renderChips(next);
        updateNet();
      } else {
        updateNet();
      }
    });
    form.addEventListener('click', (e) => {
      const chip = e.target.closest('.chip[data-amount]');
      if (chip) {
        $('amount').value = chip.dataset.amount;
        formatMoney($('amount'));
        form.querySelectorAll('.chip').forEach((c) => c.classList.remove('is-on'));
        chip.classList.add('is-on');
        updateNet();
      }
    });
    form.addEventListener('reset', () => {
      setTimeout(() => {
        currentMode = 'annual';
        renderChips('annual');
        formatAllMoney(form);
        updateNet();
      }, 0);
    });
    // 숫자 스테퍼
    form.querySelectorAll('.step-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const input = btn.closest('.field').querySelector('input[type=number]');
        const step = Number(btn.dataset.step);
        const min = Number(input.min || 0);
        const max = Number(input.max || 99);
        input.value = String(clamp(Number(input.value || 0) + step, min, max));
        updateNet();
      });
    });
    $('net-copy').addEventListener('click', () => {
      updateNet();
      const mode = segValue('mode', 'annual');
      const amount = numVal('amount', 0);
      const r = calcNet({
        monthlyGross: mode === 'annual' ? amount / 12 : amount,
        nonTaxable: numVal('nontax', 0),
        family: clamp(1 + Number(segValue('spouse', '0')) + numVal('dependents', 0), 1, 11),
        children: numVal('children', 0)
      });
      const lines = [
        '[2026년 실수령액 계산 결과]',
        '월 총급여 ' + won(r.gross) + ' (비과세 ' + won(r.nonTax) + ')',
        '국민연금 ' + won(r.pension) + ' / 건강보험 ' + won(r.health) + ' / 장기요양 ' + won(r.care) + ' / 고용보험 ' + won(r.employment),
        '소득세 ' + won(r.incomeTax) + ' / 지방소득세 ' + won(r.localTax),
        '공제 합계 ' + won(r.totalDeduction) + ' (' + (r.deductionRate * 100).toFixed(1) + '%)',
        '월 실수령액 ' + won(r.net) + ' · 연 ' + won(r.annualNet),
        '기준: 2026년 요율 + 근로소득 간이세액표(2026.3.1 시행), 공제대상가족 ' + r.family + '명'
      ];
      copyTo('net-copy', lines.join('\n'), 'net-copy-note');
    });
  }

  function initLeave() {
    const tabSev = $('tab-sev');
    const tabUe = $('tab-ue');
    function show(which) {
      const isSev = which === 'sev';
      tabSev.setAttribute('aria-selected', String(isSev));
      tabUe.setAttribute('aria-selected', String(!isSev));
      $('panel-sev').hidden = !isSev;
      $('panel-ue').hidden = isSev;
    }
    tabSev.addEventListener('click', () => show('sev'));
    tabUe.addEventListener('click', () => show('ue'));

    const sevForm = $('sev-form');
    sevForm.addEventListener('input', (e) => {
      if (e.target.classList.contains('js-amount')) formatMoney(e.target);
      updateSeverance();
    });
    sevForm.addEventListener('change', updateSeverance);
    sevForm.addEventListener('click', (e) => {
      const chip = e.target.closest('.chip[data-sev-month]');
      if (chip) {
        $('sev-pay3').value = String(Number(chip.dataset.sevMonth) * 3);
        formatMoney($('sev-pay3'));
        sevForm.querySelectorAll('.chip').forEach((c) => c.classList.remove('is-on'));
        chip.classList.add('is-on');
        updateSeverance();
      }
    });
    sevForm.addEventListener('reset', () => setTimeout(() => { formatAllMoney(sevForm); updateSeverance(); }, 0));

    const ueForm = $('ue-form');
    ueForm.addEventListener('input', (e) => {
      if (e.target.classList.contains('js-amount')) formatMoney(e.target);
      updateUnemployment();
    });
    ueForm.addEventListener('change', updateUnemployment);
    ueForm.addEventListener('reset', () => setTimeout(() => { formatAllMoney(ueForm); updateUnemployment(); }, 0));

    $('sev-copy').addEventListener('click', () => {
      const r = calcSeverance({
        join: $('join').value, leave: $('leave-date').value,
        pay3: numVal('sev-pay3', 0), bonus: numVal('sev-bonus', 0), al: numVal('sev-al', 0)
      });
      if (!r.ok) { setText('sev-copy-note', r.reason); return; }
      const lines = [
        '[2026년 퇴직금 계산 결과]',
        '재직 ' + num(r.serviceDays) + '일 · 근속 ' + r.years + '년 (퇴직소득세 기준)',
        '1일 평균임금 ' + won(r.avgDaily) + ' (3개월 ' + r.periodDays + '일)',
        '퇴직금(세전) ' + won(r.severance),
        '퇴직소득세 ' + won(r.tax.incomeTax) + ' + 지방소득세 ' + won(r.tax.localTax),
        '차인지급액 ' + won(r.tax.net),
        '기준: 근로자퇴직급여 보장법 제8조, 소득세법 제48조'
      ];
      copyTo('sev-copy', lines.join('\n'), 'sev-copy-note');
    });
    $('ue-copy').addEventListener('click', () => {
      const r = calcUnemployment({
        leave: $('ue-leave').value, pay3: numVal('ue-pay3', 0),
        insuredMonths: numVal('ue-years', 0) * 12 + numVal('ue-months', 0),
        over50: segValue('ue-age', '0') === '1', dailyHours: numVal('ue-hours', 8)
      });
      const lines = [
        '[2026년 실업급여 계산 결과]',
        '기초일액 ' + won(r.baseDaily) + ' → 1일 구직급여 ' + won(r.daily) + ' (' + ({ lower: '하한액', upper: '상한액', mid: '평균임금 60%' })[r.applied] + ')',
        '소정급여일수 ' + r.days + '일',
        '총 예상 수급액 ' + won(r.total) + ' (30일 환산 ' + won(r.monthEquiv) + ')',
        '기준: 고용보험법 제46조·별표 1, 2026년 상한 68,100원·하한 66,048원'
      ];
      copyTo('ue-copy', lines.join('\n'), 'ue-copy-note');
    });

    updateSeverance();
    updateUnemployment();
  }

  function initTabs() {
    const tabs = Array.from(document.querySelectorAll('.tab'));
    if (!tabs.length) return;
    const sections = tabs.map((t) => document.querySelector(t.getAttribute('href'))).filter(Boolean);
    if ('IntersectionObserver' in window) {
      const io = new IntersectionObserver((entries) => {
        entries.forEach((en) => {
          if (!en.isIntersecting) return;
          tabs.forEach((t) => t.classList.toggle('is-on', t.getAttribute('href') === '#' + en.target.id));
        });
      }, { rootMargin: '-120px 0px -60% 0px' });
      sections.forEach((s) => io.observe(s));
    }
  }

  function init() {
    formatAllMoney(document);
    try {
      initNet();
      updateNet();
    } catch (err) {
      console.error(err);
      setText('net-advice', '');
    }
    initLeave();
    renderCompare();
    initTabs();
  }

  // 테스트에서 쓰는 노출면 (계산 함수만)
  window.__SALARY = {
    RATES, calcNet, calcSeverance, calcUnemployment, retirementTax,
    withholdingTableTax, childCredit, serviceYearsDeduction, convertedSalaryDeduction,
    incomeTaxByBracket, unemploymentDays, table
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
