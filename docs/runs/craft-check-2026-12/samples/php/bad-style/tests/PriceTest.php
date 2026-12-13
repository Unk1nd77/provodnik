<?php

declare(strict_types=1);

namespace App\Tests;

use App\Price;
use PHPUnit\Framework\TestCase;

final class PriceTest extends TestCase
{
    public function testAddsTax(): void
    {
        self::assertSame(1200, (new Price(1000))->withTax(20));
    }

    public function testRejectsNegativeRate(): void
    {
        $this->expectException(\InvalidArgumentException::class);
        (new Price(1000))->withTax(-1);
    }
}
