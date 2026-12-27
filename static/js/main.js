// Apply sidebar state immediately before DOM is fully loaded
(function() {
    const sidebar = document.getElementById('sidebar');
    const mainContent = document.getElementById('main-content');
    
    if (sidebar && mainContent && localStorage.getItem('sidebarCollapsed') === 'true') {
        sidebar.classList.add('collapsed');
        mainContent.classList.add('collapsed');
    }
})();

document.addEventListener('DOMContentLoaded', function() {
    // Sidebar toggle functionality
    const toggleBtn = document.getElementById('toggleSidebar');
    const sidebar = document.getElementById('sidebar');
    const mainContent = document.getElementById('main-content');

    if (toggleBtn && sidebar && mainContent) {
        const mobile = window.matchMedia('(max-width: 768px)');
        const menu = document.getElementById('mobile-menu');
        const links = sidebar.querySelectorAll('.nav-item');
        links.forEach(link => link.setAttribute('aria-label', link.querySelector('.text').textContent.trim()));
        function updateSidebar() {
            const collapsed = !mobile.matches && localStorage.getItem('sidebarCollapsed') === 'true';
            links.forEach(link => {
                if (collapsed) link.title = link.getAttribute('aria-label');
                else link.removeAttribute('title');
            });
            toggleBtn.setAttribute('aria-label', mobile.matches ? 'Close menu' :
                collapsed ? 'Expand navigation' : 'Collapse navigation');
            sidebar.classList.toggle('collapsed', collapsed);
            mainContent.classList.toggle('collapsed', collapsed);
            toggleBtn.setAttribute('aria-expanded', String(!collapsed));
            if (!mobile.matches && menu.open) menu.close();
            const parent = mobile.matches ? menu : document.body;
            if (sidebar.parentElement !== parent) parent.prepend(sidebar);
        }
        updateSidebar();
        mobile.addEventListener('change', updateSidebar);
        document.getElementById('open-menu').addEventListener('click', () => menu.showModal());
        menu.addEventListener('click', event => {
            if (event.target === menu) menu.close();
        });
        toggleBtn.addEventListener('click', () => {
            if (mobile.matches) {
                menu.close();
                return;
            }
            localStorage.setItem('sidebarCollapsed', String(!sidebar.classList.contains('collapsed')));
            updateSidebar();
        });
    }



    // User dropdown menu
    const userInfo = document.querySelector('.user-info');
    const dropdown = userInfo?.querySelector('.dropdown-content');
    
    const account = userInfo?.querySelector('.account-toggle');
    if (account && dropdown) {
        function setOpen(open) {
            dropdown.classList.toggle('show', open);
            account.setAttribute('aria-expanded', String(open));
        }
        account.addEventListener('click', () => setOpen(!dropdown.classList.contains('show')));
        userInfo.addEventListener('keydown', event => {
            if (event.key === 'Escape') {
                setOpen(false);
                account.focus();
            }
        });
        function dismiss(event) {
            if (!userInfo.contains(event.target)) setOpen(false);
        }
        document.addEventListener('click', dismiss);
        document.addEventListener('focusin', dismiss);
    }
});
