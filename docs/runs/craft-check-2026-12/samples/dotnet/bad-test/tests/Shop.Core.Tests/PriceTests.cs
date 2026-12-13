namespace Shop.Core.Tests;

public class PriceTests
{
    [Fact]
    public void AddsTax() => Assert.Equal(13.00m, Price.WithTax(10m, 0.2m));

    [Fact]
    public void RejectsNegativeRate() => Assert.Throws<ArgumentOutOfRangeException>(() => Price.WithTax(10m, -1m));
}
