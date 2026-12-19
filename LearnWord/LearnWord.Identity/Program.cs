using LearnWord.Identity.Abstactions;
using LearnWord.Identity.Authorization;
using LearnWord.Identity.DAL.Context;
using LearnWord.Identity.DAL.Repositories;
using LearnWord.Identity.Middleware;
using LearnWord.Identity.Services;
using Microsoft.EntityFrameworkCore;

var builder = WebApplication.CreateBuilder(args);

// Db configuration
var connectionString = builder.Configuration.GetConnectionString("LwConnection");
builder.Services.AddDbContext<CollectionIdentityDbContext>(options =>
    options.UseNpgsql(connectionString, b => b.MigrationsAssembly("LearnWord.Identity.Migrations")));

// Add services to the container.
builder.Services.AddTransient<JwtUtils>();
builder.Services.AddTransient<CollectionIdentityRepository>();
builder.Services.AddSingleton<ISocialCollectionsHttpService, SocialCollectionsHttpService>();
builder.Services.AddTransient<SocialCollectionIdentityService>();
builder.Services.AddSingleton<ICollectionsHttpService, CollectionsHttpService>();
builder.Services.AddTransient<ICollectionIdentityService, CollectionIdentityService>();
builder.Services.AddTransient<CardIdentityRepository>();
builder.Services.AddSingleton<ILearningHttpService, LearningHttpService>();
builder.Services.AddTransient<LearningIdentityService>();
builder.Services.AddSingleton<ICoachHttpService, CoachHttpService>();
builder.Services.AddTransient<CoachIdentityService>();
builder.Services.AddSingleton<ICardHttpService, CardHttpService>();
builder.Services.AddTransient<ICardIdentityService, CardIdentityService>();
builder.Services.AddSingleton<IWordHttpService, WordHttpService>();
builder.Services.AddTransient<IWordIdentityService, WordIdentityService>();

builder.Services.AddControllers();
// Learn more about configuring Swagger/OpenAPI at https://aka.ms/aspnetcore/swashbuckle
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen();
builder.Services.AddHealthChecks();

var app = builder.Build();

// Configure the HTTP request pipeline.
if (app.Environment.IsDevelopment())
{
    app.UseSwagger();
    app.UseSwaggerUI();
}

app.UseRequestTiming();
app.UseHttpsRedirection();

app.UseMiddleware<ApiExceptionMiddleware>();

app.UseAuthorization();

app.UseMiddleware<JwtMiddleware>();

app.MapControllers();
app.MapHealthChecks("/health");

app.Run();
