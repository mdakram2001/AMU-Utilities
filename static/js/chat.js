const notice = document.querySelector('#notice');
const ask = document.querySelector('#ask');
const headers = {'Content-Type':'application/json'};
async function api(path, body) {
    const res = await fetch('/chat/' + path, {
        method: body ? 'POST' : 'GET', headers, body: JSON.stringify(body)
    });
    const data = await res.json();
    if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Check your input and retry.');
    return data;
}

if (ask) {
    function message(text, mine=false) {
        const item = document.createElement('article');
        item.textContent = text;
        if (mine) item.className = 'me';
        document.querySelector('#thread').append(item);
        item.scrollIntoView({block:'nearest'});
        return item;
    }
    api('health').then(data => {
        if (!data.ready) notice.textContent = 'ChatAMU is awaiting administrator setup.';
    }).catch(e => notice.textContent = e.message);
    ask.onsubmit = async event => {
        event.preventDefault();
        const [input, button] = ask.elements;
        const question = input.value.trim();
        if (!question || button.disabled) return;
        message(question, true);
        input.value = '';
        button.disabled = true;
        notice.textContent = 'Searching sources…';
        try {
            const data = await api('ask', {question});
            const reply = message(data.answer);
            for (const url of data.sources) {
                const link = document.createElement('a');
                link.href = url;
                link.target = '_blank';
                link.rel = 'noreferrer';
                link.textContent = '↗ ' + url;
                reply.append(link);
            }
            notice.textContent = '';
        } catch(e) {
            notice.textContent = e.message;
            if (!input.value) input.value = question;
        } finally {
            button.disabled = false;
            input.focus();
        }
    };
} else {
    headers['X-Admin-Password'] = decodeURIComponent(location.pathname.split('/').pop());
    let website;
    async function refresh() {
        try {
            const data = await api('manage');
            website = data.website;
            document.querySelector('#current').textContent = website ? 'Active website · ' + website : 'Start by indexing the main website.';
            notice.textContent = data.message + (data.configured ? '' : ' Configure OPENROUTER_API_KEY for answers.');
            for (const form of document.forms) {
                form.querySelector('button').disabled = data.busy || (form.id === 'additional' && !website);
            }
            if (data.busy) setTimeout(refresh, 2000);
        } catch(e) { notice.textContent = e.message; }
    }
    for (const form of document.forms) {
        form.onsubmit = async event => {
            event.preventDefault();
            if (website && form.id === 'main' && !confirm('Replace all indexed sources including additional pages?')) return;
            try {
                await api('manage', {mode:form.id, url:form.elements[0].value});
                await refresh();
            } catch(e) { notice.textContent = e.message; }
        };
    }
    refresh();
}
