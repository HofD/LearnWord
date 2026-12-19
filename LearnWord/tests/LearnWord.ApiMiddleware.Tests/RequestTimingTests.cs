using Xunit;

public class RequestTimingTests
{
    [Theory]
    [InlineData("/api/review/cards/123/review", "/api/review/cards/{id}/review")]
    [InlineData("/api/learning/sessions/private-id", "/api/learning/sessions/{sessionId}")]
    [InlineData("/api/private-id", "unmatched")]
    [InlineData("/api/learning/sessions/private-id/more", "unmatched")]
    public void Gateway_uses_only_configured_templates(string path, string expected)
    {
        var resolve = RequestTiming.GatewayRoutes(new[]
        {
            "/api/review/cards/{id}/review", "/api/learning/sessions/{sessionId}"
        });
        Assert.Equal(expected, resolve(path));
    }
}
