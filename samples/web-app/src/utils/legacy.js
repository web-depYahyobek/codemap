const path = require("path");
const format = require("./format");

class LegacyFormatter {
  describe(value) {
    return path.basename("price") + ": " + format.formatPrice(value);
  }
}

module.exports = { LegacyFormatter };
