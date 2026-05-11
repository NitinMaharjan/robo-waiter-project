let cart = [];

function addToCart(id, name, price) {
  const existing = cart.find(item => item.menu_item_id === id);
  if (existing) existing.quantity += 1;
  else cart.push({ menu_item_id: id, name, price, quantity: 1 });
  renderCart();
}

function renderCart() {
  const target = document.getElementById('cart-items');
  const totalEl = document.getElementById('cart-total');
  if (!target || !totalEl) return;
  target.innerHTML = '';
  let total = 0;
  cart.forEach(item => {
    total += item.price * item.quantity;
    const row = document.createElement('div');
    row.className = 'menu-item';
    row.innerHTML = `<div><strong>${item.name}</strong></div><div>${item.quantity} × Rs ${item.price}</div>`;
    target.appendChild(row);
  });
  totalEl.textContent = `Rs ${total}`;
}

async function placeOrder(table) {
  if (!cart.length) return alert('Cart is empty.');
  const items = cart.map(({ menu_item_id, quantity }) => ({ menu_item_id, quantity }));
  const res = await fetch('/api/orders', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ table_number: table, items })
  });
  const data = await res.json();
  if (data.ok) {
    alert(`Order placed. ID: ${data.order_id}`);
    cart = [];
    renderCart();
    location.reload();
  } else {
    alert(data.error || 'Order failed');
  }
}

async function updateOrderStatus(orderId, status) {
  await fetch(`/api/orders/${orderId}/status`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status })
  });
  location.reload();
}

async function markReceived(orderId) {
  await fetch(`/api/orders/${orderId}/received`, { method: 'POST' });
  location.reload();
}

async function markPaid(orderId) {
  await fetch(`/api/orders/${orderId}/pay`, { method: 'POST' });
  location.reload();
}

async function adminReset() {
  await fetch('/api/admin/reset', { method: 'POST' });
  location.reload();
}

async function emergencyStop() {
  await fetch('/api/admin/emergency_stop', { method: 'POST' });
  location.reload();
}
