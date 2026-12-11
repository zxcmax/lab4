using Moq;
using NUnit.Framework;

namespace async_tests;

[TestFixture]
public class PrimesAmountTests
{
    [Test]
    public async Task CountPrimesAmount_WaitsForParallelWorkAndReturnsAllMatches()
    {
        var entered = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        using var release = new ManualResetEventSlim();
        var service = new Mock<PrimeService>();
        service.Setup(p => p.CheckIsPrime(It.IsAny<int>())).Returns((int value) =>
        {
            if (value == 2)
            {
                entered.SetResult();
                if (!release.Wait(TimeSpan.FromSeconds(10)))
                    throw new TimeoutException("Тест не разблокировал проверку числа 2");
            }

            return value is 2 or 3 or 5 or 7;
        });
        var subject = new PrimesAmount(11);
        var counting = Task.Run(() => subject.CountPrimesAmount(service.Object));

        try
        {
            await entered.Task.WaitAsync(TimeSpan.FromSeconds(5));
            Assert.That(counting.IsCompleted, Is.False, "Проверка числа 2 ещё выполняется");
            service.Verify(p => p.ClearCache(), Times.Never());
        }
        finally
        {
            release.Set();
            await counting.WaitAsync(TimeSpan.FromSeconds(10));
        }

        Assert.That(await counting, Is.EquivalentTo(new[] { 2, 3, 5, 7 }));
        foreach (int candidate in Enumerable.Range(2, 9))
            service.Verify(p => p.CheckIsPrime(candidate), Times.Once());
        service.Verify(p => p.CheckIsPrime(It.IsAny<int>()), Times.Exactly(9));
        service.Verify(p => p.ClearCache(), Times.Once());
    }

    [TestCase(1, 0)]
    [TestCase(2, 1)]
    public void CountPrimesAmount_EmptyRangeDoesNotCheckAnyNumber(int border, int cacheClears)
    {
        var service = new Mock<PrimeService>();

        Assert.That(new PrimesAmount(border).CountPrimesAmount(service.Object), Is.Empty);
        service.Verify(p => p.CheckIsPrime(It.IsAny<int>()), Times.Never());
        service.Verify(p => p.ClearCache(), Times.Exactly(cacheClears));
    }

    [TestCase(0)]
    [TestCase(-1)]
    public void Constructor_RejectsNonPositiveBorder(int border)
    {
        Assert.Throws<ArgumentException>(() => new PrimesAmount(border));
    }

    [Test]
    public void CountPrimesAmount_WhenCheckingFailsReturnsEmptyAndClearsCache()
    {
        var service = new Mock<PrimeService>();
        service.Setup(p => p.CheckIsPrime(2)).Throws(new InvalidOperationException("Сбой проверки"));

        Assert.That(new PrimesAmount(3).CountPrimesAmount(service.Object), Is.Empty);
        service.Verify(p => p.CheckIsPrime(2), Times.Once());
        service.Verify(p => p.ClearCache(), Times.Once());
    }
}
