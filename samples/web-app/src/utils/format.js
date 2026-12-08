export function formatPrice(value) {
  return value.toFixed(2);
}

export const roundTo = (value, digits) => Number(value.toFixed(digits));
