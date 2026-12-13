<?php

declare(strict_types=1);

namespace App;

final readonly class Price
{
    public function __construct(public int $net) {}

    public function withTax(int $ratePercent): string
    {
        if ($ratePercent < 0) {
            throw new \InvalidArgumentException('ставка отрицательная');
        }

        return $this->net + intdiv($this->net * $ratePercent, 100);
    }
}
