require "json"
require_relative "shop/cart"

def run
  cart = Shop::Cart.new
  cart.add(Struct.new(:price).new(3))
  puts JSON.generate(total: cart.total)
end

run if __FILE__ == $PROGRAM_NAME
