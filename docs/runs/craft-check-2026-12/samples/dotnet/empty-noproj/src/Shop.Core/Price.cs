namespace Shop.Core;

public static class Price
{
    public static decimal WithTax(decimal net, decimal rate)
    {
        if (rate < 0)
        {
            throw new ArgumentOutOfRangeException(nameof(rate));
        }

        return decimal.Round(net * (1 + rate), 2);
    }
}
