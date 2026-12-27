// Reuse the prototype's line icons even when the external icon font is unavailable.
function staffIcons() {
    const paths = {
        'fa-chart-line': 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
        'fa-file-invoice': 'M5 3h10l4 4v14H5z M14 3v5h5 M9 12h6 M9 16h4',
        'fa-users': 'M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M12 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0 M16 4q6 3 0 7 M17 14q5 1 5 7',
        'fa-history': 'M3 4v6h6 M3 10a9 9 0 1 1 1 7 M12 7v5l4 2',
        'fa-droplet': 'M12 2C9 7 5 10 5 14a7 7 0 0 0 14 0c0-4-4-7-7-12z M9 14q0 3 3 3',
        'fa-bell': 'M4 17h16l-2-4V9a6 6 0 0 0-12 0v4z M10 20q2 3 4 0 M12 2v1',
        'fa-gauge': 'M4 18a10 10 0 1 1 16 0z M12 14l4-5 M6 12h1 M12 6v1 M17 12h1',
        'fa-wallet': 'M20 8V5L5 6a2 2 0 0 0-2 2v12h18V9H3 M21 13h-5v4h5',
        'fa-chart-pie': 'M4 3v17h17 M9 15v-4 M14 15V5 M19 15V8',
        'fa-user-shield': 'M12 2l9 4v6q0 6-9 10-9-4-9-10V6z M8 12l3 3 5-6',
        'fa-search': 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
        'fa-plus': 'M5 12h14 M12 5v14',
        'fa-calendar': 'M3 5h18v16H3z M3 10h18 M8 3v4 M16 3v4',
        'fa-print': 'M6 8V3h12v5 M6 17H2V8h20v9h-4 M6 13h12v8H6z M18 10h1',
        'fa-bars': 'M3 5h18 M3 12h18 M3 19h18',
        'fa-circle-user': 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M5 19q7-10 14 0',
    };
    document.querySelectorAll('.sidebar i, .user-info i, .dashboard i, .register i, .water-rates i').forEach(icon => {
        const key = Array.from(icon.classList).find(name => paths[name]);
        if (!key) return;
        icon.className = 'dash-icon';
        icon.setAttribute('aria-hidden', 'true');
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('viewBox', '0 0 24 24');
        const path = document.createElementNS(svg.namespaceURI, 'path');
        path.setAttribute('d', paths[key]);
        svg.append(path);
        icon.append(svg);
    });
    document.querySelectorAll('.sidebar .nav-item').forEach(link => {
        link.setAttribute('aria-label', link.querySelector('.text').textContent);
    });
}

document.addEventListener('DOMContentLoaded', staffIcons);
