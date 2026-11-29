/* Static preview: search prepared coverage and retain correction-page context. */
async function preparePages() {
  const response = await fetch('/static/meetings.json');
  if (!response.ok) throw new Error('Meeting index unavailable');
  const meetings = await response.json();
  const params = new URLSearchParams(location.search);
  if (location.pathname.replace(/\/$/, '') === '/search') {
    const query = params.get('q') || '';
    document.querySelector('#meeting-search').value = query;
    const results = document.querySelector('#static-results');
    if (!query.trim()) return;
    const heading = document.createElement('h2');
    heading.textContent = 'Search results';
    results.append(heading);
    const matches = meetings.filter(item =>
      `${item.label} ${item.day} ${item.text}`.toLowerCase().includes(query.trim().toLowerCase())
    ).sort((a, b) => b.day.localeCompare(a.day) || b.id - a.id);
    for (const item of matches) {
      const card = document.createElement('article');
      card.className = 'prose-card';
      const link = document.createElement('a');
      link.href = item.url;
      link.textContent = `${item.label} · ${item.status}`;
      card.append(link);
      results.append(card);
    }
    if (!matches.length) {
      const message = document.createElement('p');
      message.textContent = `No meetings match “${query}”. Try a date or another topic.`;
      results.append(message);
    }
  }
  if (location.pathname.replace(/\/$/, '') === '/corrections') {
    const meeting = meetings.find(item => String(item.id) === params.get('meeting'));
    if (!meeting) return;
    const context = document.createElement('div');
    context.className = 'reference-box';
    const link = document.createElement('a');
    link.href = meeting.url;
    link.textContent = `Meeting: ${meeting.label} · Return to this meeting`;
    context.append(link);
    document.querySelector('.narrow-page .prose-card').before(context);
    const address = document.createElement('code');
    address.textContent = ` ${location.origin}${meeting.url}`;
    document.querySelector('.narrow-page ol li').append(address);
  }
}
preparePages().catch(() => {
  const message = document.createElement('p');
  message.textContent = 'Meeting details could not load. Return to Meetings and try again.';
  document.querySelector('main').append(message);
});
