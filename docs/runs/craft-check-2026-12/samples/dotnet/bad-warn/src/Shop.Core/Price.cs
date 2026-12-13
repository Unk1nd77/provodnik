namespace Shop.Core;

public static class Price
{
    public static decimal WithTax(decimal net, decimal rate)
    {
        if (rate < 0)
        {
            throw new ArgumentOutOfRangeException(nameof(rate));
        }

        var unused = 1;
        return decimal.Round(net * (1 + rate), 2);
    }
}
