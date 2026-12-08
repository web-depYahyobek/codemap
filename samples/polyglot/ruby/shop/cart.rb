module Shop
  class Base
    def initialize
      @items = []
    end
  end

  class Cart < Base
    def add(item)
      @items << item
    end

    def total
      @items.sum(&:price)
    end

    private

    def reset
      @items.clear
    end
  end
end
