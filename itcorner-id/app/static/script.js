// Guard global agar seluruh listener hanya terpasang sekali walau script.js dimuat berulang
(function () {
    if (window.__itcornerScriptInitialized) {
        return;
    }
    window.__itcornerScriptInitialized = true;

    function applyAvatarFallback(avatarImg) {
        if (!avatarImg || !avatarImg.matches || !avatarImg.matches('img[data-avatar-img="true"]')) {
            return;
        }
        avatarImg.classList.add('hidden');
        if (avatarImg.nextElementSibling) {
            avatarImg.nextElementSibling.classList.remove('hidden');
        }
    }

    function checkBrokenAvatars() {
        document.querySelectorAll('img[data-avatar-img="true"]').forEach(function (img) {
            if (img.complete && img.naturalWidth === 0) {
                applyAvatarFallback(img);
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', checkBrokenAvatars);
    } else {
        checkBrokenAvatars();
    }

// Script untuk Toggle Show/Hide Password
document.addEventListener('DOMContentLoaded', function () {
    // 1. Ambil elemen ikon mata dan input password berdasarkan ID-nya
    const togglePassword = document.querySelector('#togglePassword');
    const password = document.querySelector('#password');

    // 2. Pastikan elemennya ada di halaman sebelum menjalankan fungsi klik
    if (togglePassword && password) {
        togglePassword.addEventListener('click', function () {
            // 3. Cek tipe input: jika 'password' ubah jadi 'text', jika tidak kembalikan jadi 'password'
            const type = password.getAttribute('type') === 'password' ? 'text' : 'password';
            password.setAttribute('type', type);

            // 4. Tambahkan atau hapus efek warna biru pada ikon saat aktif
            this.classList.toggle('text-blue-600');
        });
    }
});
// Script khusus untuk Register (2 Password Toggle)
document.addEventListener('DOMContentLoaded', function () {
    function setupRegisterToggle(toggleId, inputId) {
        const toggle = document.getElementById(toggleId);
        const input = document.getElementById(inputId);

        if (toggle && input) {
            toggle.addEventListener('click', function () {
                const type = input.getAttribute('type') === 'password' ? 'text' : 'password';
                input.setAttribute('type', type);
                this.classList.toggle('text-blue-600');
            });
        }
    }

    // Jalankan untuk register
    setupRegisterToggle('togglePassword1', 'password');
    setupRegisterToggle('togglePassword2', 'confirm_password');
});
function getCsrfHeaders() {
    const token = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content');

    if (!token) {
        console.error("Token CSRF tidak ditemukan. Request dibatalkan.");
        return null;
    }

    return { "X-CSRFToken": token };
}

// AGAR CART TIDAK REALOD JIKA DI KLIK +
function addToCart(event, formElement) {
    event.preventDefault(); // Mencegah reload halaman

    const formData = new FormData(formElement);
    const csrfHeaders = getCsrfHeaders();
    if (!csrfHeaders) return;

    fetch("/add-to-cart", {
        method: "POST",
        headers: csrfHeaders,
        body: formData
    })
    .then(async response => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.error || "Gagal menambahkan produk.");
        }
        return data;
    })
    .then(data => {
        if (data.status === 'success') {
            const cartBadge = document.getElementById("cart-count");
            if (cartBadge) {
                cartBadge.innerText = data.cart_count;
            }
        }
    })
    .catch(error => {
        console.error("Error:", error);
        alert(error.message);
    });
}

// Fungsi untuk menambah/mengurangi jumlah produk di halaman cart
function updateCartQuantity(productId, action) {
    const formData = new FormData();
    formData.append('product_id', productId);
    formData.append('action', action);

    const csrfHeaders = getCsrfHeaders();
    if (!csrfHeaders) return;

    fetch('/update-cart', {
        method: 'POST',
        headers: csrfHeaders,
        body: formData
    })
    .then(async response => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.error || "Gagal mengupdate keranjang");
        }
        return data;
    })
    .then(data => {
        if (data.status === 'success') {
            window.location.reload(); // Refresh halaman untuk memperbarui total harga
        }
    })
    .catch(error => {
        console.error("Error:", error);
        alert(error.message);
    });
}

// Fungsi untuk menghapus produk dari keranjang
function removeFromCart(productId) {
    const formData = new FormData();
    formData.append('product_id', productId);

    const csrfHeaders = getCsrfHeaders();
    if (!csrfHeaders) return;

    fetch('/remove-from-cart', {
        method: 'POST',
        headers: csrfHeaders,
        body: formData
    })
    .then(response => {
        if (!response.ok) throw new Error("Gagal menghapus produk");
        return response.json();
    })
    .then(data => {
        if (data.status === 'success') {
            window.location.reload(); // Refresh halaman setelah hapus
        }
    })
    .catch(error => console.error("Error:", error));
}
// Preview gambar produk pada halaman Admin
document.addEventListener('DOMContentLoaded', function () {
    const imageInput = document.getElementById('product-image');
    const imagePreview = document.getElementById('image-preview');
    const placeholder = document.getElementById('preview-placeholder');

    // Pastikan elemen tersedia di halaman
    if (!imageInput || !imagePreview || !placeholder) {
        return;
    }

    let currentPreviewUrl = null;

    imageInput.addEventListener('change', function () {
        const file = this.files[0];

        // Bersihkan preview sebelumnya
        if (currentPreviewUrl) {
            URL.revokeObjectURL(currentPreviewUrl);
            currentPreviewUrl = null;
        }

        imagePreview.src = '';
        imagePreview.classList.add('hidden');
        placeholder.classList.remove('hidden');

        if (!file) {
            return;
        }

        // Memeriksa tipe file
        const allowedTypes = [
            'image/jpeg',
            'image/png',
            'image/webp'
        ];

        if (!allowedTypes.includes(file.type)) {
            alert('Format gambar harus JPG, PNG, atau WebP.');
            this.value = '';
            return;
        }

        // Memeriksa ukuran file maksimal 2 MB
        if (file.size > 2 * 1024 * 1024) {
            alert('Ukuran gambar maksimal 2 MB.');
            this.value = '';
            return;
        }

        // Membuat URL sementara untuk menampilkan gambar
        currentPreviewUrl = URL.createObjectURL(file);

        imagePreview.src = currentPreviewUrl;
        imagePreview.classList.remove('hidden');
        placeholder.classList.add('hidden');
    });
});

// Sinkronisasi badge keranjang saat halaman ditampilkan kembali
window.addEventListener('pageshow', function () {
    const cartBadge = document.getElementById('cart-count');

    if (!cartBadge) return;

    fetch('/cart-count', {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store'
    })
    .then(response => {
        if (!response.ok) {
            throw new Error('Gagal mengambil jumlah keranjang terbaru.');
        }
        return response.json();
    })
    .then(data => {
        if (Number.isInteger(data.cart_count)) {
            cartBadge.innerText = data.cart_count;
        }
    })
    .catch(error => console.error('Cart badge:', error));
});

// Delegated CSP-friendly event handlers (menggantikan inline onclick/onchange/onsubmit/onerror)
    document.addEventListener('DOMContentLoaded', function () {
        const autoDismissAlerts = document.querySelectorAll('[data-flash-alert="true"][data-auto-dismiss="true"]');
        autoDismissAlerts.forEach(function (el) {
            setTimeout(function () {
                el.classList.add('opacity-0');
                setTimeout(function () {
                    if (el && el.parentNode) el.remove();
                }, 300);
            }, 3000);
        });
    });

    document.addEventListener('click', function (event) {
        const flashDismissBtn = event.target.closest('[data-flash-dismiss="true"]');
        if (flashDismissBtn) {
            const alertBox = flashDismissBtn.closest('[data-flash-alert]');
            if (alertBox) alertBox.remove();
            return;
        }

        const toggleBtn = event.target.closest('[data-toggle-target]');
        if (toggleBtn) {
            const targetEl = document.getElementById(toggleBtn.dataset.toggleTarget);
            if (targetEl) targetEl.classList.toggle('hidden');
            return;
        }

        const printBtn = event.target.closest('[data-print-page="true"]');
        if (printBtn) {
            window.print();
            return;
        }

        const cartBtn = event.target.closest('[data-cart-action]');
        if (cartBtn) {
            const action = cartBtn.dataset.cartAction;
            const productId = cartBtn.dataset.id;
            if (action === 'decrease' || action === 'increase') {
                updateCartQuantity(productId, action);
            } else if (action === 'remove') {
                removeFromCart(productId);
            }
            return;
        }

        const addToCartBtn = event.target.closest('[data-add-to-cart-btn="true"]');
        if (addToCartBtn && addToCartBtn.form) {
            addToCart(event, addToCartBtn.form);
            return;
        }

        const confirmBtn = event.target.closest('button[data-confirm-message], a[data-confirm-message]');
        if (confirmBtn && !confirm(confirmBtn.dataset.confirmMessage)) {
            event.preventDefault();
        }
    });

    document.addEventListener('change', function (event) {
        const autoSubmitEl = event.target.closest('[data-auto-submit="true"]');
        if (!autoSubmitEl || !autoSubmitEl.form) return;
        if (autoSubmitEl.type === 'file') {
            if (autoSubmitEl.files && autoSubmitEl.files.length > 0) {
                autoSubmitEl.form.submit();
            }
        } else {
            autoSubmitEl.form.submit();
        }
    });

    document.addEventListener('submit', function (event) {
        const addToCartForm = event.target.closest('form[data-add-to-cart-form="true"]');
        if (addToCartForm) {
            addToCart(event, addToCartForm);
            return;
        }

        const confirmForm = event.target.closest('form[data-confirm-message]');
        if (confirmForm && !confirm(confirmForm.dataset.confirmMessage)) {
            event.preventDefault();
        }
    });

    document.addEventListener('error', function (event) {
        applyAvatarFallback(event.target);
    }, true);

    function onDomReady(callback) {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', callback);
        } else {
            callback();
        }
    }

    // 1. Toggle alamat tersimpan vs alamat baru pada checkout.html
    function initCheckoutAddressToggle() {
        const addressSelect = document.getElementById('address_id');
        const addressFields = document.getElementById('new-address-fields');

        if (!addressSelect || !addressFields) return;

        const fields = addressFields.querySelectorAll(
            "input:not([type='checkbox']), textarea"
        );

        function toggleAddressFields() {
            const useNewAddress = addressSelect.value === '';
            addressFields.classList.toggle('hidden', !useNewAddress);

            fields.forEach(function (field) {
                field.disabled = !useNewAddress;
                field.required = useNewAddress;
            });
        }

        addressSelect.addEventListener('change', toggleAddressFields);
        toggleAddressFields();
    }

    // 1b. Toggle tampilan informasi rekening simulasi Transfer Manual pada checkout.html
    function initCheckoutPaymentMethodInfo() {
        const paymentSelect = document.getElementById('metode_pembayaran');
        const infoPanel = document.getElementById('manual-bank-info-panel');
        if (!paymentSelect || !infoPanel) return;

        const bankCards = infoPanel.querySelectorAll('[data-manual-bank-card]');

        function syncManualBankInfo() {
            const selected = paymentSelect.value || '';
            let matched = false;

            bankCards.forEach(function (card) {
                const isMatch = card.getAttribute('data-manual-bank-card') === selected;
                card.classList.toggle('hidden', !isMatch);
                if (isMatch) {
                    matched = true;
                }
            });

            infoPanel.classList.toggle('hidden', !matched);
        }

        paymentSelect.addEventListener('change', syncManualBankInfo);
        syncManualBankInfo();
    }

    // 2. Dismiss notifikasi pesanan menggunakan localStorage pada orders.html
    function initOrderNotifications() {
        const STORAGE_KEY = 'itcorner_dismissed_order_notifs';
        const container = document.querySelector('[data-order-notifications="true"]');
        if (!container) return;

        function loadDismissed() {
            try {
                const raw = localStorage.getItem(STORAGE_KEY);
                return raw ? JSON.parse(raw) : {};
            } catch (e) {
                return {};
            }
        }

        function saveDismissed(map) {
            try {
                localStorage.setItem(STORAGE_KEY, JSON.stringify(map));
            } catch (e) {}
        }

        function syncContainerVisibility() {
            const visibleItems = container.querySelectorAll('[data-order-notif-item="true"]:not(.hidden)');
            if (visibleItems.length === 0) {
                container.classList.add('hidden');
            }
        }

        const dismissed = loadDismissed();
        const items = container.querySelectorAll('[data-order-notif-item="true"]');
        items.forEach(function (item) {
            const orderId = item.getAttribute('data-order-id');
            const eventType = item.getAttribute('data-event-type');
            if (orderId && dismissed[orderId] === eventType) {
                item.classList.add('hidden');
            }

            const btn = item.querySelector('[data-dismiss-order-notif="true"]');
            if (btn) {
                btn.addEventListener('click', function (e) {
                    e.preventDefault();
                    e.stopPropagation();
                    if (orderId && eventType) {
                        const current = loadDismissed();
                        current[orderId] = eventType;
                        saveDismissed(current);
                    }
                    item.classList.add('hidden');
                    syncContainerVisibility();
                });
            }
        });

        syncContainerVisibility();
    }

    // 3. Pembayaran Midtrans Snap pada order_detail.html (tanpa inline onerror)
    function initMidtransSnap() {
        const card = document.getElementById('midtrans-payment-card');
        const payBtn = document.getElementById('pay-midtrans-btn');
        const infoEl = document.getElementById('midtrans-ui-info');
        const snapScript = document.getElementById('midtrans-snap-script');
        if (!card || !payBtn) return;

        let currentToken = card.dataset.snapToken || '';
        let isSnapOpen = false;
        let snapLoadFailed = typeof window.snap === 'undefined';
        const tokenEndpoint = card.dataset.tokenEndpoint || '';
        const detailUrl = card.dataset.detailUrl || window.location.href;
        const autoOpen = card.dataset.autoOpen === 'true';
        const snapLoadErrorMsg = 'Skrip Midtrans Snap gagal dimuat di browser. Muat ulang halaman atau gunakan tautan Snap Simulator jika tersedia.';

        function setInfo(text) {
            if (infoEl) infoEl.textContent = text;
        }

        function resetButton() {
            isSnapOpen = false;
            payBtn.disabled = false;
        }

        function markSnapLoadFailed() {
            snapLoadFailed = true;
            if (!isSnapOpen) {
                setInfo(snapLoadErrorMsg);
            }
        }

        if (snapScript) {
            snapScript.addEventListener('error', markSnapLoadFailed);
            snapScript.addEventListener('load', function () {
                snapLoadFailed = typeof window.snap === 'undefined';
            });
        }

        async function launchSnap() {
            if (isSnapOpen) return;
            isSnapOpen = true;
            payBtn.disabled = true;
            try {
                if (!currentToken) {
                    setInfo('Menyiapkan sesi pembayaran Midtrans Snap...');
                    const meta = document.querySelector('meta[name="csrf-token"]');
                    const resp = await fetch(tokenEndpoint, {
                        method: 'POST',
                        headers: {
                            'X-CSRFToken': meta ? meta.getAttribute('content') : ''
                        }
                    });
                    const contentType = resp.headers.get('content-type') || '';
                    const data = contentType.includes('application/json')
                        ? await resp.json()
                        : {};
                    if (!resp.ok || !data.snap_token) {
                        const fallbackMsg = resp.status === 429
                            ? 'Terlalu banyak permintaan pembuatan sesi pembayaran. Silakan tunggu sebentar.'
                            : 'Gagal memuat sesi pembayaran Midtrans.';
                        setInfo(data.error || fallbackMsg);
                        resetButton();
                        return;
                    }
                    currentToken = data.snap_token;
                }

                if (typeof window.snap === 'undefined') {
                    snapLoadFailed = true;
                } else {
                    snapLoadFailed = false;
                }

                if (snapLoadFailed || typeof window.snap === 'undefined') {
                    setInfo(snapLoadErrorMsg);
                    resetButton();
                    return;
                }

                window.snap.pay(currentToken, {
                    onSuccess: function () {
                        setInfo('Simulasi selesai. Memeriksa status pembayaran dari Midtrans...');
                        if (typeof window.__itcornerSyncMidtransStatus === 'function') {
                            window.__itcornerSyncMidtransStatus({ redirectAfter: true });
                        } else {
                            window.location.href = detailUrl;
                        }
                    },
                    onPending: function () {
                        setInfo('Menunggu penyelesaian pembayaran. Memeriksa status terbaru...');
                        if (typeof window.__itcornerSyncMidtransStatus === 'function') {
                            window.__itcornerSyncMidtransStatus({ redirectAfter: true });
                        } else {
                            window.location.href = detailUrl;
                        }
                    },
                    onError: function () {
                        resetButton();
                        setInfo('Pembayaran gagal atau ditolak pada Midtrans Snap.');
                    },
                    onClose: function () {
                        resetButton();
                        setInfo('Jendela pembayaran ditutup. Anda dapat melanjutkan pembayaran kapan saja sebelum kedaluwarsa.');
                    }
                });
            } catch (err) {
                resetButton();
                setInfo('Terjadi kendala jaringan saat membuka Midtrans Snap.');
            }
        }

        payBtn.addEventListener('click', launchSnap);
        if (autoOpen && currentToken) {
            if (snapLoadFailed || typeof window.snap === 'undefined') {
                setInfo(snapLoadErrorMsg);
            } else {
                launchSnap();
            }
        } else if (snapLoadFailed) {
            setInfo(snapLoadErrorMsg);
        }
    }

    // 4. AJAX review pembayaran Admin pada admin/payments.html
    document.addEventListener('click', async function (event) {
        const link = event.target.closest('a[data-payment-review]');

        if (
            !link ||
            event.button !== 0 ||
            event.ctrlKey ||
            event.metaKey ||
            event.shiftKey ||
            event.altKey
        ) {
            return;
        }

        const panel = document.getElementById('payment-detail-panel');
        event.preventDefault();

        if (!panel) {
            window.location.assign(link.href);
            return;
        }

        panel.setAttribute('aria-busy', 'true');

        try {
            const response = await fetch(link.href, {
                method: 'GET',
                credentials: 'same-origin',
                cache: 'no-store',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            });

            if (!response.ok) {
                throw new Error('Gagal mengambil detail pembayaran.');
            }

            const html = await response.text();
            const parsedPage = new DOMParser().parseFromString(html, 'text/html');
            const updatedPanel = parsedPage.querySelector('#payment-detail-panel');

            if (!updatedPanel) {
                throw new Error('Panel detail pembayaran tidak ditemukan.');
            }

            const clonedChildren = Array.from(updatedPanel.childNodes).map(function (node) {
                return document.importNode(node, true);
            });
            panel.replaceChildren.apply(panel, clonedChildren);
            panel.removeAttribute('aria-busy');

            const selectedId = new URL(
                link.href,
                window.location.origin
            ).searchParams.get('inv');

            document.querySelectorAll('[data-payment-row]').forEach(function (row) {
                row.classList.toggle(
                    'bg-blue-50/50',
                    row.dataset.paymentRow === selectedId
                );
            });

            window.history.replaceState({}, '', link.href);
        } catch (error) {
            window.location.assign(link.href);
        }
    });

    // 5. Form baris spesifikasi dinamis pada admin/products.html
    function initProductSpecificationForm() {
        const list = document.getElementById('specification-list');
        const addButton = document.getElementById('add-specification');
        const counter = document.getElementById('specification-counter');

        if (!list || !addButton) return;

        const MAX_ROWS = 30;

        function updateCounter() {
            const count = list.querySelectorAll('.specification-row').length;
            if (counter) {
                counter.textContent = `${count}/${MAX_ROWS} atribut digunakan.`;
            }
            addButton.disabled = count >= MAX_ROWS;
            addButton.classList.toggle('opacity-50', count >= MAX_ROWS);
            addButton.classList.toggle('cursor-not-allowed', count >= MAX_ROWS);
        }

        function createRow() {
            const row = document.createElement('div');
            row.className = 'specification-row grid grid-cols-1 md:grid-cols-[1fr_1.5fr_auto] gap-2 items-center';

            const name = document.createElement('input');
            name.type = 'text';
            name.name = 'attribute_name[]';
            name.maxLength = 80;
            name.placeholder = 'Nama atribut';
            name.className = 'w-full bg-white border border-slate-200 rounded-xl p-3 text-xs text-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500';

            const value = document.createElement('input');
            value.type = 'text';
            value.name = 'attribute_value[]';
            value.maxLength = 300;
            value.placeholder = 'Nilai spesifikasi';
            value.className = name.className;

            const remove = document.createElement('button');
            remove.type = 'button';
            remove.className = 'remove-specification text-rose-600 hover:bg-rose-50 text-xs font-semibold px-3 py-2 rounded-lg';
            remove.textContent = 'Hapus';

            row.append(name, value, remove);
            return row;
        }

        addButton.addEventListener('click', function () {
            if (list.querySelectorAll('.specification-row').length >= MAX_ROWS) {
                return;
            }

            const row = createRow();
            list.appendChild(row);
            row.querySelector('input[name="attribute_name[]"]').focus();
            updateCounter();
        });

        list.addEventListener('click', function (event) {
            const removeButton = event.target.closest('.remove-specification');
            if (!removeButton) return;

            const rows = list.querySelectorAll('.specification-row');

            if (rows.length === 1) {
                const inputs = rows[0].querySelectorAll('input');
                inputs.forEach(function (input) {
                    input.value = '';
                });
            } else {
                removeButton.closest('.specification-row').remove();
            }

            updateCounter();
        });

        updateCounter();
    }

    // 6. Polling status transaksi Midtrans pada order_detail.html
    function initMidtransStatusPolling() {
        const card = document.getElementById('midtrans-payment-card');
        const statusBtn = document.getElementById('midtrans-status-btn');
        const infoEl = document.getElementById('midtrans-ui-info');
        if (!card || !statusBtn) return;

        const statusEndpoint = card.dataset.statusEndpoint || '';
        const detailUrl = card.dataset.detailUrl || window.location.href;
        if (!statusEndpoint) return;

        let isChecking = false;
        let pendingRedirect = false;
        let activeSyncPromise = null;

        function setStatusInfo(text) {
            if (infoEl) infoEl.textContent = text;
        }

        function hasStatusProgressed(data) {
            if (!data || typeof data !== 'object') return false;
            if (data.changed) return true;
            if (data.order_status && data.order_status !== 'Menunggu Pembayaran') {
                return true;
            }
            if (
                data.payment_status &&
                ['Disetujui', 'Perlu Rekonsiliasi', 'Ditolak', 'Dibatalkan'].includes(data.payment_status)
            ) {
                return true;
            }
            if (data.payment_status === 'Menunggu Approval' && document.getElementById('pay-midtrans-btn')) {
                return true;
            }
            return false;
        }

        function syncMidtransStatus(options) {
            const opts = options || {};
            const redirectAfter = Boolean(opts.redirectAfter);
            if (redirectAfter) {
                pendingRedirect = true;
            }
            if (isChecking && activeSyncPromise) {
                return activeSyncPromise;
            }

            isChecking = true;
            statusBtn.disabled = true;
            setStatusInfo('Memeriksa status pembayaran ke Midtrans...');

            activeSyncPromise = (async function () {
                let shouldRedirect = pendingRedirect;
                try {
                    const csrfHeaders = getCsrfHeaders();
                    if (!csrfHeaders) {
                        setStatusInfo('Token CSRF tidak ditemukan. Muat ulang halaman.');
                        return;
                    }

                    const resp = await fetch(statusEndpoint, {
                        method: 'POST',
                        headers: csrfHeaders,
                        credentials: 'same-origin'
                    });
                    const contentType = resp.headers.get('content-type') || '';
                    const data = contentType.includes('application/json')
                        ? await resp.json()
                        : {};

                    if (!resp.ok) {
                        const fallbackErr = resp.status === 429
                            ? 'Pemeriksaan status baru saja dilakukan. Silakan tunggu sebentar.'
                            : 'Kendala sementara saat memeriksa status ke Midtrans. Pembayaran Anda tidak dibatalkan; silakan coba kembali.';
                        setStatusInfo(data.error || fallbackErr);
                        return;
                    }

                    setStatusInfo(data.message || 'Status pembayaran berhasil diperiksa.');
                    if (hasStatusProgressed(data)) {
                        shouldRedirect = true;
                    }
                } catch (err) {
                    setStatusInfo('Kendala jaringan saat memeriksa status ke Midtrans. Pembayaran Anda tidak dibatalkan; silakan coba beberapa saat lagi.');
                } finally {
                    const finalRedirect = shouldRedirect || pendingRedirect;
                    isChecking = false;
                    pendingRedirect = false;
                    activeSyncPromise = null;
                    if (finalRedirect) {
                        window.location.href = detailUrl;
                    } else {
                        statusBtn.disabled = false;
                    }
                }
            })();

            return activeSyncPromise;
        }

        window.__itcornerSyncMidtransStatus = syncMidtransStatus;
        statusBtn.addEventListener('click', function () {
            syncMidtransStatus({ redirectAfter: false });
        });
    }

    onDomReady(function () {
        initCheckoutAddressToggle();
        initCheckoutPaymentMethodInfo();
        initOrderNotifications();
        initMidtransStatusPolling();
        initMidtransSnap();
        initProductSpecificationForm();
    });
})();
