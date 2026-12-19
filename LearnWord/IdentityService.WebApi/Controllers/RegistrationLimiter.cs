using System.Threading.RateLimiting;

namespace IdentityService.WebApi.Controllers;

// IdentityService sits behind a gateway. Do not treat the gateway IP or a
// client-supplied forwarding header as the caller's identity.
public sealed class RegistrationLimiter : IDisposable
{
    private readonly PartitionedRateLimiter<string> recipients =
        PartitionedRateLimiter.Create<string, string>(email =>
            RateLimitPartition.GetFixedWindowLimiter(email, _ => new FixedWindowRateLimiterOptions
            {
                PermitLimit = 6,
                Window = TimeSpan.FromMinutes(15),
                QueueLimit = 0
            }));

    public bool TryAcquire(string email)
    {
        using var lease = recipients.AttemptAcquire(email.Trim().Normalize().ToUpperInvariant());
        return lease.IsAcquired;
    }

    public void Dispose() => recipients.Dispose();
}
