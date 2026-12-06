(() => {
  'use strict';
  const data = window.PUBLIC_DATA;
  const league = document.getElementById('league');
  const season = document.getElementById('season');
  const metric = document.getElementById('metric');
  const chart = document.getElementById('chart');
  const body = document.getElementById('results-body');
  const models = [
    { key: 'frequency', label: 'Sıklık' },
    { key: 'elo', label: 'Elo' },
    { key: 'poisson', label: 'Poisson' }
  ];
  const metrics = {
    brier: { label: 'Brier puanı', direction: 'Düşük değer daha iyidir.', max: 1, percent: false },
    log_loss: { label: 'Log kaybı', direction: 'Düşük değer daha iyidir.', max: 1.2, percent: false },
    accuracy: { label: 'Doğruluk', direction: 'Yüksek değer daha iyidir.', max: 1, percent: true },
    top_ece: { label: 'Üst sınıf ECE', direction: 'Düşük değer daha iyidir.', max: .25, percent: true }
  };
  const format = (value, percent) => percent
    ? new Intl.NumberFormat('tr-TR', { style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)
    : new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 3, maximumFractionDigits: 3 }).format(value);

  function render() {
    const chosen = data.rows.find(row => row.league === league.value && row.season === season.value);
    const selectedMetric = metrics[metric.value];
    if (!chosen || !selectedMetric) return;
    const title = `${data.leagues[league.value]} · ${season.value.replace('-', '/')}`;
    document.getElementById('chart-title').textContent = title;
    document.getElementById('sample-chip').textContent = `${chosen.n} karşılaşma`;
    document.getElementById('metric-description').textContent = `${selectedMetric.label} · ${selectedMetric.direction.toLocaleLowerCase('tr-TR')}`;
    document.getElementById('chart-note').textContent = `Çubuk ölçeği: 0–${format(selectedMetric.max, selectedMetric.percent)}. Sayısal değerler sağda ve aşağıdaki tabloda yer alır.`;
    document.getElementById('table-caption-text').textContent = `Seçili ölçüm: ${selectedMetric.label}. ${selectedMetric.direction}`;
    document.getElementById('reading-dynamic').textContent = chosen.monthClusters < 10
      ? `Bu pencerede ${chosen.monthClusters} ay kümesi bulunur. Özellikle 2026/27 sonuçlarında küçük örneklem ve eksikler nedeniyle güçlü çıkarım yapılmamalıdır.`
      : `Bu pencerede ${chosen.monthClusters} ay kümesi ve ${chosen.n} değerlendirilmiş karşılaşma bulunur.`;

    const small = document.getElementById('small-sample');
    small.hidden = chosen.monthClusters >= 10;
    small.textContent = small.hidden ? '' : 'Kısmi sezon: yalnızca ' + chosen.monthClusters + ' ay kümesi. Bu değerlerin belirsizliği yüksektir; küçük farklar güçlü kanıt değildir.';
    chart.classList.toggle('low-sample', !small.hidden);
    document.getElementById('dynamic-caption').textContent = 'Altı dönem için ' + selectedMetric.label + ' sonuçları. ' + selectedMetric.direction;
    chart.replaceChildren();
    const chartText = [];
    for (const model of models) {
      const value = chosen.models[model.key][metric.value];
      const printable = format(value, selectedMetric.percent);
      chartText.push(`${model.label}: ${printable}`);
      const row = document.createElement('div');
      row.className = 'chart-row';
      const name = document.createElement('span');
      name.className = 'model-name';
      name.textContent = model.label;
      const track = document.createElement('span');
      track.className = 'bar-track';
      track.setAttribute('aria-hidden', 'true');
      const bar = document.createElement('span');
      bar.className = `bar ${model.key}`;
      bar.style.width = `${Math.max(0, Math.min(100, value / selectedMetric.max * 100))}%`;
      track.append(bar);
      const number = document.createElement('span');
      number.className = 'bar-value';
      number.textContent = printable;
      row.append(name, track, number);
      chart.append(row);
    }
    chart.setAttribute('aria-label', `${title}, ${selectedMetric.label}. ${chartText.join('; ')}. ${selectedMetric.direction}`);

    body.replaceChildren();
    for (const row of data.rows) {
      const tr = document.createElement('tr');
      if (row === chosen) {
        tr.className = 'selected';
        tr.setAttribute('aria-current', 'true');
      }
      const cells = [data.leagues[row.league], row.season.replace('-', '/'), String(row.n), ...models.map(model => format(row.models[model.key][metric.value], selectedMetric.percent))];
      cells.forEach((value, index) => {
        const cell = document.createElement(index === 0 ? 'th' : 'td');
        if (index === 0) cell.scope = 'row';
        if (index >= 2) cell.className = 'numeric';
        cell.textContent = value;
        tr.append(cell);
      });
      body.append(tr);
    }
  }
  [league, season, metric].forEach(control => control.addEventListener('change', render));
  render();
})();
