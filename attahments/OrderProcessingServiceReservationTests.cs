using Moq;
using NUnit.Framework;

namespace Shop.Orders.Tests;

public partial class OrderProcessingServiceTests
{
    [Test]
    public async Task ReservationsAreAwaitedInOrderBeforeCharging()
    {
        using var source = new CancellationTokenSource();
        var token = source.Token;
        var first = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        var second = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        var secondStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var request = Request(Lines(new OrderLine("A", 2, 10m), new OrderLine("B", 3, 10m)));
        _inventory.Setup(i => i.TryReserveAsync("A", 2, token)).Returns(first.Task);
        _inventory.Setup(i => i.TryReserveAsync("B", 3, token))
            .Callback(() => secondStarted.TrySetResult()).Returns(second.Task);

        var placement = CreateSut().PlaceOrderAsync(request, token);
        try
        {
            Assert.That(placement.IsCompleted, Is.False);
            _inventory.Verify(i => i.TryReserveAsync("A", 2, token), Times.Once());
            _inventory.Verify(i => i.TryReserveAsync("B", 3, token), Times.Never());
            VerifyNothingCharged();
            VerifyNothingSaved();

            first.SetResult(true);
            await secondStarted.Task.WaitAsync(TimeSpan.FromSeconds(5));
            Assert.That(placement.IsCompleted, Is.False);
            VerifyNothingCharged();
            VerifyNothingSaved();
        }
        finally
        {
            first.TrySetResult(true);
            second.TrySetResult(true);
            await placement.WaitAsync(TimeSpan.FromSeconds(5));
        }

        Assert.That((await placement).Order?.Status, Is.EqualTo(OrderStatus.Confirmed));
        _inventory.Verify(i => i.TryReserveAsync(It.IsAny<string>(), It.IsAny<int>(), token), Times.Exactly(2));
        VerifyNothingReleased();
        _payments.Verify(p => p.ChargeAsync(It.IsAny<PaymentRequest>(), token), Times.Once());
    }

    [Test]
    public async Task FirstRejectedReservationStopsBeforeLaterLinesAndSideEffects()
    {
        using var source = new CancellationTokenSource();
        var request = Request(Lines(new OrderLine("A", 2, 10m), new OrderLine("B", 3, 10m)));
        _inventory.Setup(i => i.TryReserveAsync("A", 2, source.Token)).ReturnsAsync(false);

        var result = await CreateSut().PlaceOrderAsync(request, source.Token);

        AssertFailure(result, FailureReason.OutOfStock);
        _inventory.Verify(i => i.TryReserveAsync("A", 2, source.Token), Times.Once());
        _inventory.VerifyNoOtherCalls();
        VerifyNothingCharged();
        VerifyNothingSaved();
        VerifyNothingSent();
    }

    [Test]
    public async Task PartialRollbackUsesIndependentTokenAndIsAwaitedBeforeReturning()
    {
        using var source = new CancellationTokenSource();
        var releaseStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var release = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var request = Request(Lines(
            new OrderLine("A", 2, 10m), new OrderLine("B", 3, 10m), new OrderLine("C", 4, 10m)));
        _inventory.Setup(i => i.TryReserveAsync("B", 3, source.Token)).Returns(() =>
        {
            source.Cancel();
            return Task.FromResult(false);
        });
        _inventory.Setup(i => i.ReleaseAsync("A", 2, CancellationToken.None))
            .Callback(() => releaseStarted.TrySetResult()).Returns(release.Task);

        var placement = CreateSut().PlaceOrderAsync(request, source.Token);
        try
        {
            await releaseStarted.Task.WaitAsync(TimeSpan.FromSeconds(5));
            Assert.That(placement.IsCompleted, Is.False, "Освобождение резерва ещё выполняется");
            VerifyNothingCharged();
        }
        finally
        {
            release.TrySetResult();
            await placement.WaitAsync(TimeSpan.FromSeconds(5));
        }

        AssertFailure(await placement, FailureReason.OutOfStock);
        _inventory.Verify(i => i.TryReserveAsync("A", 2, source.Token), Times.Once());
        _inventory.Verify(i => i.TryReserveAsync("B", 3, source.Token), Times.Once());
        _inventory.Verify(i => i.ReleaseAsync("A", 2, CancellationToken.None), Times.Once());
        _inventory.VerifyNoOtherCalls();
        VerifyNothingCharged();
        VerifyNothingSaved();
        VerifyNothingSent();
    }
}
