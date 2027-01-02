const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

export function fee(paise) {
  return paise === 0 ? "Free" : rupees.format(paise / 100);
}

export function weeks(n) {
  return n === 1 ? "1 week" : `${n} weeks`;
}
