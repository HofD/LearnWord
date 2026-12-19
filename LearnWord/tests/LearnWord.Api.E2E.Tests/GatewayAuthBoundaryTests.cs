using System.Net;
using System.Net.Http.Json;
using System.Reflection;
using Xunit;
using Xunit.Sdk;

namespace LearnWord.Api.E2E.Tests;

public class GatewayAuthBoundaryTests
{
    private sealed class GatewayFactAttribute : FactAttribute
    {
        public GatewayFactAttribute()
        {
            if (!string.Equals(Environment.GetEnvironmentVariable("LEARNWORD_E2E"), "true", StringComparison.OrdinalIgnoreCase))
                Skip = "Run the local gateway with LEARNWORD_E2E=true.";
        }
    }

    [GatewayFact]
    public async Task HealthCheck_IsHandledBeforeOcelot()
    {
        using var client = new HttpClient();
        var gateway = Environment.GetEnvironmentVariable("LEARNWORD_GATEWAY_URL") ?? "http://localhost:5100";
        using var response = await client.GetAsync(new Uri(new Uri(gateway), "/health"));
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
    }

    [Theory]
    [E2EProtectedRouteData]
    public async Task ProtectedGatewayRoutes_WithoutBearerToken_ReturnUnauthorized(HttpRequestMessage request)
    {
        using var httpClient = new HttpClient
        {
            BaseAddress = new Uri(Environment.GetEnvironmentVariable("LEARNWORD_GATEWAY_URL") ?? "http://localhost:5100")
        };

        using var response = await httpClient.SendAsync(request);

        Assert.Equal(HttpStatusCode.Unauthorized, response.StatusCode);
    }

    private sealed class E2EProtectedRouteDataAttribute : DataAttribute
    {
        public E2EProtectedRouteDataAttribute()
        {
            if (!string.Equals(Environment.GetEnvironmentVariable("LEARNWORD_E2E"), "true", StringComparison.OrdinalIgnoreCase))
            {
                Skip = "Set LEARNWORD_E2E=true and run local Docker to execute gateway E2E tests.";
            }
        }

        public override IEnumerable<object[]> GetData(MethodInfo testMethod)
        {
            yield return [new HttpRequestMessage(HttpMethod.Get, "/api/collections")];
            yield return [new HttpRequestMessage(HttpMethod.Get, "/api/learning/collections/1/today")];
            yield return [new HttpRequestMessage(HttpMethod.Get, "/api/learning/collections/1/summary")];
            yield return [new HttpRequestMessage(HttpMethod.Post, "/api/learning/collections/1/sessions")];
            yield return [new HttpRequestMessage(HttpMethod.Get, "/api/learning/cards/1/state")];
            yield return [new HttpRequestMessage(HttpMethod.Get, "/api/learning/cards/1/attempts")];
            yield return [new HttpRequestMessage(HttpMethod.Get, "/api/learning/sessions/11111111-1111-1111-1111-111111111111")];
            yield return [new HttpRequestMessage(HttpMethod.Post, "/api/learning/sessions/11111111-1111-1111-1111-111111111111/complete")];
            yield return [new HttpRequestMessage(HttpMethod.Get, "/api/social/collections")];
            yield return [new HttpRequestMessage(HttpMethod.Get, "/api/social/collections/11111111-1111-1111-1111-111111111111")];
            yield return [new HttpRequestMessage(HttpMethod.Post, "/api/social/collections/11111111-1111-1111-1111-111111111111/fork")];
            yield return [new HttpRequestMessage(HttpMethod.Put, "/api/collections/1/visibility")
            {
                Content = JsonContent.Create(new { visibility = 2 })
            }];
            yield return [new HttpRequestMessage(HttpMethod.Post, "/api/cards")
            {
                Content = JsonContent.Create(new { collectionId = 1, words = Array.Empty<object>() })
            }];
            yield return [new HttpRequestMessage(HttpMethod.Post, "/api/cards/1/words")
            {
                Content = JsonContent.Create(new { value = "cat", transcription = "kat", translation = "cat" })
            }];
        }
    }
}
