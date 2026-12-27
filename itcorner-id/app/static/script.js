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
})();
